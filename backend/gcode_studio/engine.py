"""
Bambu G-code & 3MF Preset Engine
Modifies Bambu Studio .3mf projects and raw .gcode files with 18+ presets.
Specifically tuned for Bambu Lab A1 / A1 mini (with full AMS Lite awareness),
and compatible with P1 / X1 / generic Marlin G-code.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


BAMBU_EXE = r"C:\Program Files\Bambu Studio\bambu-studio.exe"
CUSTOM_PRESETS_FILE = Path(__file__).parent / "custom_presets.json"


def _get_bambu_studio_root() -> Optional[Path]:
    """Resolve Bambu Studio config root safely without ever falling back to relative CWD."""
    override = (os.environ.get("BAMBUSPOOL_STUDIO_APPDATA_DIR") or "").strip()
    if override:
        return Path(override)
    appdata = (os.environ.get("APPDATA") or "").strip()
    if appdata:
        return Path(appdata) / "BambuStudio"
    try:
        from ..bambu_studio import get_bambu_studio_appdata_dir
        found = get_bambu_studio_appdata_dir()
        if found is not None:
            return Path(found)
    except Exception:
        pass
    return None


_MAX_ZIP_MEMBER_BYTES = 64 * 1024 * 1024
_MAX_ZIP_META_BYTES = 16 * 1024 * 1024


def _read_zip_member_capped(
    zf: zipfile.ZipFile,
    member: Any,
    max_bytes: int = _MAX_ZIP_MEMBER_BYTES,
) -> bytes:
    """Safely read a ZIP member with strict compressed-header & streaming decompression limits."""
    info = member if isinstance(member, zipfile.ZipInfo) else zf.getinfo(member)
    if info.file_size > max_bytes:
        raise ValueError(
            f"Wpis '{info.filename}' w archiwum przekracza limit bezpieczeństwa ({info.file_size} > {max_bytes} B)"
        )
    chunks: List[bytes] = []
    total = 0
    with zf.open(info, "r") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(
                    f"Rozpakowany wpis '{info.filename}' przekracza limit bezpieczeństwa ({max_bytes} B)"
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _get_printer_thermal_caps(printer_name: str = "") -> Dict[str, int]:
    """Return physical nozzle & bed temperature caps (°C) for a Bambu/Orca printer model."""
    low = (printer_name or "").strip().lower()
    if "h2" in low:
        return {"nozzle_max": 350, "bed_max": 120}
    if "x1e" in low:
        return {"nozzle_max": 320, "bed_max": 120}
    if any(k in low for k in ("x1c", "x1 carbon", "x1")):
        return {"nozzle_max": 300, "bed_max": 110}
    if any(k in low for k in ("p1p", "p1s", "p2")):
        return {"nozzle_max": 300, "bed_max": 100}
    if "mini" in low or "a1m" in low:
        return {"nozzle_max": 300, "bed_max": 80}
    if "a1" in low:
        return {"nozzle_max": 300, "bed_max": 100}
    if low:
        return {"nozzle_max": 300, "bed_max": 110}
    return {"nozzle_max": 300, "bed_max": 80}


def _get_bambu_exe() -> Optional[Path]:
    """Resolve bambu-studio executable dynamically (respecting BAMBU_EXE override and OS install paths)."""
    if BAMBU_EXE and os.path.isfile(BAMBU_EXE):
        return Path(BAMBU_EXE)
    try:
        from ..bambu_studio import find_bambu_studio_exe
        found = find_bambu_studio_exe()
        if found is not None and Path(found).is_file():
            return Path(found)
    except Exception:
        pass
    return None


def _detect_bambu_preset_version() -> str:
    """Detect installed Bambu Studio preset schema version (falls back to 02.09.02.62)."""
    try:
        from ..bambu_studio import detect_bambu_studio_preset_version
        ver = detect_bambu_studio_preset_version(_get_bambu_studio_root())
        if ver and str(ver).strip():
            return str(ver).strip()
    except Exception:
        pass
    return "02.09.02.62"



@dataclass
class Preset:
    id: str
    name: str
    category: str
    icon: str
    short_desc: str
    details: str
    badge: str = "AMS Safe"  # "AMS Safe", "Speed", "Silent", "G-code", "Uwaga", "🟢 Bezpieczny", "🟡 Ostrożnie", "🟠 Mniej bezpieczny", "🔴 Ryzyko / Limit"
    supports_3mf: bool = True
    supports_gcode: bool = True
    requires_param: Optional[str] = None  # e.g. "pause_layer"
    default_param: str = ""
    watch_out: str = ""  # Short warning shown directly on card ("Na co uważać")
    sub_group: str = ""  # Optional sub-filter group (e.g. "PLA Basic", "PLA Matte", "PETG Basic", "PETG HF", "Inne")


# ---------------------------------------------------------------------------
# Preset Catalog (18 presets across 4 categories)
# ---------------------------------------------------------------------------

PRESETS: List[Preset] = [
    # --- START & PRZYGOTOWANIE ---
    Preset(
        id="daily_driver_start",
        name="Codzienny Szybki Start (AMS Safe)",
        category="Start & Przygotowanie",
        icon="☕",
        short_desc="Złoty środek na co dzień: AMS + szybki flush + krótka linia prime (~2.5 min krócej).",
        details=(
            "Najlepszy codzienny start G-code dla A1 / A1 mini z AMS Lite: zachowuje ładowanie AMS, "
            "bazowanie G28 i wczytaną siatkę G29.2 S1. Usuwa melodię, test wibracji, długie szorowanie dyszy "
            "i kalibrację przepływu, skraca flush do 30 mm oraz zostawia krótką linię rozruchową 35 mm."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="turbo_start_ams",
        name="Turbo Start (AMS Safe)",
        category="Start & Przygotowanie",
        icon="⚡",
        short_desc="Oszczędza ~2.5 min startu, ZACHOWUJE ładowanie AMS!",
        details=(
            "Zostawia fabryczne ładowanie filamentu AMS (M620/M621), bazowanie G28 i wczytanie siatki G29.2 S1.\n"
            "Usuwa: melodię startową, test wibracji (M970/M974), długie szorowanie dyszy (wipe nozzle) "
            "oraz kalibrację przepływu (M983/M984)."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="parallel_preheat",
        name="Szybkie Grzanie Równoległe",
        category="Start & Przygotowanie",
        icon="🔥",
        short_desc="Usuwa zbędne chłodzenie dyszy do 100°C i przyspiesza nagrzewanie startowe.",
        details=(
            "Usuwa czekanie na schłodzenie dyszy (M109 S100 H170) oraz wyłączanie dyszy przed M190 (M104 S0), "
            "utrzymując dyszę w gotowości na 140°C podczas dogrzewania stołu — oszczędza 30–60 s na każdym starcie."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="force_full_calibration",
        name="Wymuś Pełny ABL + Flow Cal",
        category="Start & Przygotowanie",
        icon="🧪",
        short_desc="Wymusza poziomowanie stołu (G29) i kalibrację przepływu (M983) na starcie.",
        details=(
            "Odkomentowuje flagi g29_before_print_flag=1 oraz extrude_cali_flag=1 w start G-code. "
            "Świetne przy pierwszym druku po zmianie płyty roboczej, dyszy albo nowego filamentu."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="short_prime_line",
        name="Krótka linia rozruchowa (35 mm)",
        category="Start & Przygotowanie",
        icon="📐",
        short_desc="Skraca linię testową z przodu stołu do zgrabnych 35 mm.",
        details=(
            "Zastępuje długą, wieloetapową linię kalibracyjną z przodu stołu krótką, czystą linią prime 35 mm "
            "(X68→X103). Czyści ciśnienie w dyszy, zajmuje mniej miejsca i zużywa mniej filamentu."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="z_offset_plus_002",
        name="Z-Offset +0.02 mm (Mniejszy docisk)",
        category="Start & Przygotowanie",
        icon="⬆️",
        short_desc="Podnosi dyszę o +0.02 mm na 1. warstwie (mniej stopy słonia / idealne pod PETG).",
        details=(
            "Koryguje G29.1 Z o +0.02 mm (np. dla Textured PEI z -0.02 na 0.00). "
            "Ratuje przed szorowaniem dyszą po 1. warstwie, falowaniem i stopą słonia."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="z_offset_minus_002",
        name="Z-Offset -0.02 mm (Mocniejszy docisk)",
        category="Start & Przygotowanie",
        icon="⬇️",
        short_desc="Obniża dyszę o -0.02 mm na 1. warstwie (lepsze klejenie przy szczelinach).",
        details=(
            "Koryguje G29.1 Z o -0.02 mm (np. dla Textured PEI z -0.02 na -0.04). "
            "Pomaga gdy linie pierwszej warstwy się nie stykają albo słabo łapią płyty."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="ultra_start_no_ams",
        name="Ultra Start (Bez ponownego AMS)",
        category="Start & Przygotowanie",
        icon="🚀",
        short_desc="Ekspresowy start (~15s) gdy filament jest już w głowicy.",
        details=(
            "Zastępuje start G-code lekką procedurą: grzanie stołu + dysza 140°C (bez wycieku), "
            "bazowanie G28 T145, wczytanie siatki G29.2 S1, dogrzanie w rogu i krótka linia rozruchowa.\n"
            "UWAGA: Nie ładuje filamentu z AMS — używaj tylko, gdy filament jest już załadowany!"
        ),
        badge="Uwaga: Bez AMS",
        supports_gcode=False,
    ),
    Preset(
        id="half_flush_poop",
        name="Poop Saver (Mniej odpadu -70%)",
        category="Start & Przygotowanie",
        icon="💩",
        short_desc="Skraca startowe płukanie z 100 mm do 25 mm filamentu.",
        details=(
            "Zmniejsza ekstrudowane ilości płukania w start G-code (G1 E50 -> G1 E15 / E10), "
            "znacząco zmniejszając 'kupkę' przy starcie z tym samym kolorem."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="bed_heat_soak_2min",
        name="Wygrzewanie stołu Heat Soak (2 min)",
        category="Start & Przygotowanie",
        icon="🔥",
        short_desc="Czeka 2 min po nagrzaniu stołu przed startem — koniec z podwijaniem rogów!",
        details=(
            "CO ROBI:\n"
            "• Po osiągnięciu docelowej temperatury stołu (M190) czeka 120 s (G4 S120), aby cała płyta wyrównała temperaturę aż po same krawędzie.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Wydłuża start o 2 minuty — używaj głównie do dużych płaskich modeli i PETG Basic."
        ),
        badge="AMS Safe",
        watch_out="Dodaje 2 min na starcie, ale mocno redukuje odklejanie rogów na dużych wydrukach i PETG.",
    ),
    Preset(
        id="plate_textured_pei",
        name="Płyta robocza: Textured PEI (Teksturowana)",
        category="Start & Przygotowanie",
        icon="🟨",
        short_desc="Przełącza projekt .3mf na płytę Textured PEI Plate (fabryczna chropowata A1 mini).",
        details=(
            "CO ROBI:\n"
            "• Ustawia curr_bed_type = 'Textured PEI Plate' w pliku .3mf (idealne do przerabiania plików z MakerWorlda ustawionych na inną płytę).\n"
            "• Działa również hurtowo na wielu plikach naraz!"
        ),
        badge="AMS Safe",
        supports_gcode=False,
    ),
    Preset(
        id="plate_smooth_pei",
        name="Płyta robocza: Smooth PEI / High Temp (Gładka)",
        category="Start & Przygotowanie",
        icon="⬜",
        short_desc="Przełącza projekt .3mf na gładką płytę Smooth PEI / High Temp Plate.",
        details=(
            "CO ROBI:\n"
            "• Ustawia curr_bed_type = 'High Temp Plate' w pliku .3mf i pilnuje poprawnej temperatury stołu (hot_plate_temp).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Przy drukowaniu PETG na gładkiej płycie Smooth PEI ZAWSZE użyj kleju w sztyfcie jako separatora, bo inaczej PETG potrafi wyrwać powłokę PEI!"
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Dla PETG na gładkiej Smooth PEI użyj kleju jako separatora — inaczej mocno przywiera!",
    ),
    Preset(
        id="plate_supertack",
        name="Płyta robocza: Bambu Cool Plate SuperTack",
        category="Start & Przygotowanie",
        icon="🟦",
        short_desc="Przełącza projekt .3mf na płytę SuperTack (niska temp. stołu ~45°C PLA / ~70°C PETG).",
        details=(
            "CO ROBI:\n"
            "• Ustawia curr_bed_type = 'Supertack Plate' i dba o poprawną temperaturę supertack_plate_temp (45°C dla PLA, 70°C dla PETG).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• SuperTack trzyma bardzo mocno — nie zrywaj na siłę gorących cienkich wydruków, daj płycie chwilę ostygnąć."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="SuperTack bardzo mocno trzyma wydruki — zdejmuj delikatnie po lekkim ostygnięciu.",
    ),
    Preset(
        id="plate_3rdparty_peo",
        name="Płyta robocza: Zamiennik PEO / PEY / Holo (QR OFF)",
        category="Start & Przygotowanie",
        icon="🌈",
        short_desc="Ustawia gładką płytę (High Temp) i automatycznie wyłącza sprawdzanie kodu QR (G39.4)!",
        details=(
            "CO ROBI:\n"
            "• Przełącza .3mf na gładką płytę 'High Temp Plate' oraz usuwa sprawdzanie znacznika QR płyty (G39.4), żeby drukarka nie zatrzymywała się z błędem 'Build plate marker not detected'.\n"
            "• Świetne do płyt z efektami (karbon, gwiazdki, trójkąty PEO/PEY/PEH) z AliExpress/Allegro.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Przed drukiem umyj płytę PEO/PEY płynem do naczyń (nie samym IPA), bo inaczej PLA słabo trzyma."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Płyty z efektem PEO/PEY myj ciepłą wodą z płynem do naczyń (tłuszcz palców niszczy przyczepność).",
    ),
    Preset(
        id="plate_cool",
        name="Płyta robocza: Bambu Cool Plate (Zimna)",
        category="Start & Przygotowanie",
        icon="❄️",
        short_desc="Ustawia Cool Plate w .3mf (35°C dla PLA, Z-offset 0.00 mm).",
        details=(
            "CO ROBI:\n"
            "• Ustawia curr_bed_type = 'Cool Plate' w .3mf, aktualizuje plate_1.json i czyści nadpisania płyt z MakerWorld.\n"
            "• Pilnuje bezpiecznej temperatury cool_plate_temp (35°C dla PLA).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Na klasycznym Cool Plate stosuj klej w sztyfcie (glue stick) przy PLA i nie drukuj na niej PETG bez warstwy rozdzielającej."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Na Cool Plate stosuj klej w sztyfcie jako warstwę rozdzielającą, żeby nie uszkodzić naklejki.",
    ),

    # --- WYŁĄCZANIE FUNKCJI (GRANULARNE PRZEŁĄCZNIKI) ---
    Preset(
        id="disable_vibration_sweep",
        name="Wyłącz test wibracji (M970/M974)",
        category="Wyłączanie funkcji",
        icon="🔇",
        short_desc="Pomija startowe brzęczenie silników i skan rezonansu (~20s szybciej).",
        details=(
            "Wycina wyłącznie blok skanowania rezonansu M970/M974 ze start G-code. "
            "Cała reszta (AMS, bazowanie, czyszczenie dyszy, ABL) działa normalnie!"
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="disable_flow_calibration",
        name="Wyłącz kalibrację przepływu (M983)",
        category="Wyłączanie funkcji",
        icon="🚫",
        short_desc="Pomija dynamiczną kalibrację przepływu na starcie (~45s + mniej odpadu).",
        details=(
            "Usuwa sekcję extrude_cali_flag (M983/M984) ze start G-code. "
            "Drukarka nie marnuje czasu ani filamentu na ponowną kalibrację dobrze znanego PLA/PETG."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="disable_bed_leveling",
        name="Wyłącz poziomowanie stołu (ABL G29)",
        category="Wyłączanie funkcji",
        icon="📐",
        short_desc="Pomija skanowanie G29, wczytuje zapisaną siatkę stołu (~60–90s szybciej).",
        details=(
            "Wycina blok G29 A1 (auto bed leveling) i zostawia wczytanie zapisanej siatki G29.2 S1 + szybki home G28 T145. "
            "Idealne gdy nie zmieniałeś płyty roboczej od poprzedniego druku."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="skip_nozzle_wipe",
        name="Wyłącz szorowanie dyszy (Wipe)",
        category="Wyłączanie funkcji",
        icon="🧹",
        short_desc="Pomija długą sekcję 'wipe nozzle' (~70s krócej, mniej zużycia płyty).",
        details="Usuwa długą procedurę wielokrotnego wycierania dyszy z tyłu płyty i jej schładzania/nagrzewania.",
        badge="AMS Safe",
    ),
    Preset(
        id="no_prime_line",
        name="Wyłącz linię rozruchową (Prime)",
        category="Wyłączanie funkcji",
        icon="📏",
        short_desc="Usuwa linię testową/rozruchową z przodu stołu.",
        details="Wycina sekcję 'extrude cali test' / linię prime na przedniej krawędzi — przydatne przy dużych modelach.",
        badge="AMS Safe",
    ),
    Preset(
        id="mute_sounds",
        name="Wyłącz WSZYSTKIE dźwięki (Mute)",
        category="Wyłączanie funkcji",
        icon="🔇",
        short_desc="Wycisza melodie startowe i końcowe (M1006).",
        details="Usuwa wszystkie komendy głośniczka/silników M1006 z G-code startowego i końcowego. Idealne na noc.",
        badge="AMS Safe",
    ),
    Preset(
        id="mute_start_sound_only",
        name="Wyłącz tylko melodię startową",
        category="Wyłączanie funkcji",
        icon="🔕",
        short_desc="Cisza na starcie, ale zostawia sygnał dźwiękowy po zakończeniu druku.",
        details="Usuwa komendy M1006 tylko ze start G-code — nadal usłyszysz melodię, gdy wydruk będzie gotowy!",
        badge="AMS Safe",
    ),
    Preset(
        id="mute_end_sound_only",
        name="Wyłącz tylko melodię końcową",
        category="Wyłączanie funkcji",
        icon="🔕",
        short_desc="Nie budzi melodią o 3 w nocy po skończeniu wydruku.",
        details="Usuwa komendy M1006 wyłącznie z end G-code.",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_tangle_detect",
        name="Wyłącz wykrywanie splątania (M620.3)",
        category="Wyłączanie funkcji",
        icon="🧵",
        short_desc="Wyłącza czujnik splątania filamentu (brak fałszywych pauz na kartonach).",
        details="Zmienia M620.3 W1 na M620.3 W0 w start G-code. Pomaga przy cięższych szpulach lub własnych przewijkach.",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_plate_detect",
        name="Wyłącz sprawdzanie płyty (G39.4)",
        category="Wyłączanie funkcji",
        icon="🪪",
        short_desc="Pomija detekcję płyty roboczej (idealne na zamienniki bez kodu QR).",
        details="Usuwa blok build_plate_detect_flag / G39.4 ze start G-code.",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_clump_detect",
        name="Wyłącz sprawdzanie zatorów (Clump)",
        category="Wyłączanie funkcji",
        icon="🔍",
        short_desc="Wyłącza zjazdy głowicy do krawędzi na sprawdzanie gluta (G39 / G39.3).",
        details=(
            "Usuwa z time_lapse_gcode bloki g39_3rd_layer_detect_flag i g39_detection_flag (G39 / G39.3), "
            "eliminując okresowe pauzy głowicy i nitkowanie."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="disable_spaghetti_detect",
        name="Wyłącz wykrywanie spaghetti (M981)",
        category="Wyłączanie funkcji",
        icon="🍝",
        short_desc="Wyłącza M981 S1 — brak fałszywych zatrzymań na ciemnym filamencie.",
        details="Zmienia M981 S1 na M981 S0 (lub dodaje M981 S0) aby kamera nie pauzowała dobrych wydruków.",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_logo_lamp",
        name="Wyłącz lampkę / logo głowicy",
        category="Wyłączanie funkcji",
        icon="💡",
        short_desc="Wyłącza podświetlenie M960 S5 P0 (ciemny tryb nocny).",
        details="Zamienia M960 S5 P1 na M960 S5 P0 w start G-code, gasząc lampkę na głowicy.",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_pei_z_offset",
        name="Wyłącz auto-offset Textured PEI (-0.02)",
        category="Wyłączanie funkcji",
        icon="📏",
        short_desc="Usuwa G29.1 Z-0.02 dla płyty Textured PEI.",
        details="Wyłącza automatyczne obniżanie dyszy o -0.02 mm na Textured PEI (przydatne przy nadmiernym docisku).",
        badge="AMS Safe",
    ),
    Preset(
        id="disable_motor_noise_cancel",
        name="Wyłącz redukcję hałasu silników (M982.2)",
        category="Wyłączanie funkcji",
        icon="⚙️",
        short_desc="Wyłącza M982.2 S1 (cog noise reduction) na starcie.",
        details="Zamienia M982.2 S1 na M982.2 S0 — przydatne diagnostycznie lub przy testach VFA.",
        badge="G-code",
    ),
    Preset(
        id="disable_ams_unload_end",
        name="Nie cofaj filamentu do AMS na końcu",
        category="Wyłączanie funkcji",
        icon="🔁",
        short_desc="Zostawia filament w głowicy po wydruku (zero odpadu przy serii tym samym kolorem!).",
        details=(
            "Usuwa sekcję 'pull back filament to AMS' (M620 S255 ... M621 S255) z end G-code. "
            "Świetne do druku seryjnego jednym kolorem — kolejny wydruk nie musi znowu ładować i płukać!\n"
            "UWAGA: Przed ręczną zmianą szpuli użyj opcji Unload na ekranie drukarki."
        ),
        badge="Uwaga",
    ),

    # --- SZYBKOŚĆ & SPORT ---
    Preset(
        id="speed_benchy_5min",
        name="SpeedBenchy ~7 min (Płaski pokład + Safe 26 mm³/s)",
        category="Szybkość & Sport",
        icon="🏎️",
        short_desc="Szybki Benchy 100% skali bez zapadniętego pokładu i bez zatykania ekstrudera (AMS Safe).",
        details=(
            "Warstwa 0.30 mm, 1 ściana 0.50 mm, 3 górne warstwy (0.9 mm), 15% lightning pod pokładem, "
            "bridge 120 mm/s, overlap 25%, bezpieczny flow 26 mm³/s @ 230°C (nie zatka A1 mini!). "
            "Zachowuje fabryczny start G-code z ładowaniem AMS."
        ),
        badge="Speed",
        supports_gcode=False,
    ),
    Preset(
        id="sport_mode_124",
        name="Tryb Sport 124% (od 2. warstwy)",
        category="Szybkość & Sport",
        icon="⚡",
        short_desc="1. warstwa bezpiecznie 100%, od 2. warstwy M220 S124.",
        details=(
            "Wstrzykuje komendę M220 S124 na zmianie na 2. warstwę. "
            "Pierwsza warstwa drukuje się z normalną prędkością dla przyczepności, reszta o 24% szybciej."
        ),
        badge="Speed",
    ),
    Preset(
        id="ludicrous_166",
        name="Tryb Ludicrous 166% (+10°C)",
        category="Szybkość & Sport",
        icon="🔥",
        short_desc="Od 2. warstwy M220 S166 oraz +10°C na dyszy!",
        details=(
            "Pierwsza warstwa na 100%, a od 2. warstwy włącza tryb Ludicrous (M220 S166) i podbija temperaturę dyszy "
            "o +10°C, aby hotend nadążył z topieniem PLA."
        ),
        badge="Speed",
    ),
    Preset(
        id="disable_timelapse",
        name="Wyłącz Timelapse / Clump Check",
        category="Szybkość & Sport",
        icon="🎬",
        short_desc="Usuwa ruchy timelapse i sprawdzanie zatorów na każdej warstwie.",
        details=(
            "Czyści time_lapse_gcode (usuwa parkowanie głowicy i komendy G39.3/M971 co warstwę). "
            "Skraca szacowany i rzeczywisty czas druku oraz eliminuje nitkowanie."
        ),
        badge="AMS Safe",
    ),
    Preset(
        id="strip_slow_modifiers",
        name="Usuń spowalniające modyfikatory",
        category="Szybkość & Sport",
        icon="✂️",
        short_desc="Usuwa ukryte bryły-modyfikatory z projektów .3mf.",
        details=(
            "Wiele projektów z MakerWorld (jak SpeedBoatRace) zawiera ukryte kostki-modyfikatory spowalniające "
            "ściany do 50–90 mm/s. Ten preset czysto je usuwa z 3dmodel.model i model_settings.config."
        ),
        badge="Speed",
        supports_gcode=False,
    ),

    # --- JAKOŚĆ & CISZA ---
    Preset(
        id="night_silent_mode",
        name="Tryb Nocny / Cichy (50% + Mute)",
        category="Jakość & Cisza",
        icon="🌙",
        short_desc="M220 S50 od 2. warstwy, wyciszone dźwięki, miękkie przyspieszenia.",
        details=(
            "Włącza prędkość 50% (M220 S50), ogranicza przyspieszenia do 4000 mm/s², "
            "wycisza melodie M1006 i obniża hałas wentylatora części (max 70%). Idealne na noc!"
        ),
        badge="Silent",
    ),
    Preset(
        id="silk_quality_walls",
        name="Silk / Wysoki Połysk (Smooth Walls)",
        category="Jakość & Cisza",
        icon="💎",
        short_desc="Zewnętrzne ściany 60 mm/s, przyspieszenie 3000 mm/s².",
        details=(
            "Zwalnia zewnętrzne ściany do 60 mm/s i przyspieszenie do 3000 mm/s², ustawia spójną prędkość "
            "dla równego połysku na PLA Silk / PETG."
        ),
        badge="AMS Safe",
        supports_gcode=False,
    ),
    Preset(
        id="bulletproof_first_layer",
        name="Pancerna 1. warstwa (Adhesion+)",
        category="Jakość & Cisza",
        icon="🛡️",
        short_desc="1. warstwa 35 mm/s, +5°C stół, brak nawiewu przez 3 warstwy.",
        details=(
            "Maksymalna przyczepność do stołu: prędkość 1. warstwy 35 mm/s, przyspieszenie 1200 mm/s², "
            "wyłączony wentylator przez pierwsze 3 warstwy i +5°C temperatury stołu na starcie."
        ),
        badge="AMS Safe",
        supports_gcode=False,
    ),
    Preset(
        id="temp_boost_10",
        name="Temp Boost (+10°C dysza)",
        category="Jakość & Cisza",
        icon="🌡️",
        short_desc="Podbija temperaturę dyszy o +10°C (lepsza spójność / przepływ).",
        details="Zwiększa temperaturę druku dyszy o +10°C (bezpiecznie max 260°C) w profilu lub G-code.",
        badge="AMS Safe",
    ),
    Preset(
        id="zhop_off",
        name="Z-Hop OFF (0 mm — Płaskie PLA / Max ostrość)",
        category="Jakość & Cisza",
        icon="⬇️",
        short_desc="Wyłącza podskok Z (z_hop=0) — krótszy czas druku i zero nitek z pauz Z na prostych modelach PLA.",
        details=(
            "CO ROBI:\n"
            "• Ustawia wysokość podskoku Z na 0 mm (z_hop=0 + nadpisanie filament_z_hop=0), eliminując podnoszenie głowicy przy retrakcji.\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Płaskie, stabilne modele z PLA (pudełka, tabliczki, uchwyty, podstawki) bez cienkich wież i stromych nawisów.\n"
            "• Gdy chcesz minimalny czas przejazdów i brak drobnych nitek powstających podczas pionowego podnoszenia dyszy.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Na wysokich, wąskich detalach, podporach drzewiastych lub wypełnieniu Grid dysza może zahaczyć o wydruk — wtedy użyj Z-Hop 0.6–0.8 mm."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Najlepszy do płaskich, prostych modeli PLA — unikaj przy wysokich wieżach i podporach drzewiastych.",
    ),
    Preset(
        id="zhop_spiral_04",
        name="Z-Hop Spiral 0.4 mm (Anty-nitka: PETG / PLA / Figurki)",
        category="Jakość & Cisza",
        icon="🌀",
        short_desc="Spiralny podskok 0.4 mm (Spiral Lift, powyżej 0.2 mm) — skutecznie zrywa nitki w PETG i przy częstych przejazdach.",
        details=(
            "CO ROBI:\n"
            "• Ustawia z_hop=0.4 mm, tryb Spiral Lift oraz retract_lift_above=0.2 mm (omija 1. warstwę dla czystego spodu).\n"
            "• Ruch spiralny przy retrakcji fizycznie 'ukręca' i zrywa ciągnącą się nitkę zanim głowica odjedzie.\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Uniwersalny wybór pod PETG, PLA z wieloma detalami / wyspami oraz figurki, gdzie zależy Ci na czystości bez pajęczyn.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Nieznacznie wydłuża wydruk (zwykle +2–5%) względem braku Z-Hop."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Najlepszy uniwersalny Z-Hop anty-nitkowy pod PETG i PLA; pomija 1. warstwę (powyżej 0.2 mm).",
    ),
    Preset(
        id="zhop_slope_04",
        name="Z-Hop Slope 0.4 mm (Szybki & Gładki: PLA Silk / Estetyka)",
        category="Jakość & Cisza",
        icon="📐",
        short_desc="Skośny podskok 0.4 mm (Slope Lift, powyżej 0.2 mm) — płynne przejścia bez kropek na szwie, idealny pod PLA Silk.",
        details=(
            "CO ROBI:\n"
            "• Ustawia z_hop=0.4 mm, tryb Slope Lift (skośny najazd pod kątem) oraz retract_lift_above=0.2 mm.\n"
            "• Głowica unosi się płynnie w ruchu zamiast zatrzymywać pionowo nad ścianką — brak bąbelków i zgrubień przy szwie.\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Modele dekoracyjne, wazy, obudowy oraz błyszczące PLA Silk / Glossy, gdzie liczy się gładka ścianka zewnętrzna.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Przy bardzo wąskich, wysokich kolumnach lub podporach drzewiastych bezpieczniejszy jest pionowy Normal Lift (0.8 mm)."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Płynne, szybkie podnoszenie skośne pod PLA Silk i gładkie szwy; na bardzo cienkie wieże wybierz Normal 0.8 mm.",
    ),
    Preset(
        id="zhop_overhang_06",
        name="Z-Hop Nawisy & Wypełnienie 0.6 mm (Anty-szorowanie)",
        category="Jakość & Cisza",
        icon="🌊",
        short_desc="Spiral Lift 0.6 mm + omijanie ścian (reduce_crossing_wall) — likwiduje tarcie dyszy o wypełnienie i podwijające się nawisy.",
        details=(
            "CO ROBI:\n"
            "• Podnosi prześwit Z-Hop do 0.6 mm w trybie Spiral Lift (powyżej 0.2 mm) oraz włącza omijanie ścian zewnętrznych (reduce_crossing_wall=1).\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Gdy słyszysz charakterystyczne 'tyrkanie / szorowanie' dyszy po wypełnieniu (Grid/Cubic) lub podwiniętych krawędziach nawisów.\n"
            "• Świetny kompromis między ochroną przed zahaczeniem a niskim nitkowaniem (szczególnie w PETG i dużych modelach PLA).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Na bardzo wysokich, chwiejnych wieżach (np. cienkie podpory drzewiaste >10 cm) wybierz Z-Hop Wysoki 0.8 mm (Normal Lift)."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Eliminuje szorowanie dyszy po wypełnieniu i podwiniętych nawisach (+ włącza omijanie ścian).",
    ),
    Preset(
        id="zhop_safe_08",
        name="Z-Hop Wysoki 0.8 mm (Wysokie / Cienkie modele & Podpory)",
        category="Jakość & Cisza",
        icon="🏗️",
        short_desc="Pionowy Normal Lift 0.8 mm + omijanie ścian — chroni cienkie wieże i podpory drzewiaste przed przewróceniem przez dyszę.",
        details=(
            "CO ROBI:\n"
            "• Ustawia wysoki pionowy skok z_hop=0.8 mm (Normal Lift, powyżej 0.2 mm) + omijanie ścian zewnętrznych (reduce_crossing_wall=1).\n"
            "• Pionowe uniesienie natychmiast odrywa dyszę nad krawędzią, dając maksymalny bezpieczny prześwit nad modelem i podporami.\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Wysokie, wąskie modele o małej podstawie, figurki z cienkimi elementami (miecze, antenki), wydruki wieloobiektowe i wysokie podpory drzewiaste.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Przy wilgotnym filamencie wyższy Z-Hop może lekko zwiększyć nitkowanie (upewnij się, że filament jest suchy)."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Maksymalna ochrona przed strąceniem wysokich modeli i podpór; przy wilgotnym PETG mogą pojawić się lekkie nitki.",
    ),
    Preset(
        id="tree_support_antiknock",
        name="🌲 Podpory Drzewiaste Anty-Łamanie — Pełna Prędkość (Tree Strong + 2 ściany + Gyroid + Z-Hop)",
        category="Jakość & Cisza",
        icon="🌲",
        short_desc="Koniec ze strącaniem podpór drzewiastych BEZ zwalniania druku: Tree Strong, 2 ścianki gałęzi, Brim 8 mm, Gyroid, omijanie ścian i Spiral Lift 0.6 mm!",
        details=(
            "CO ROBI (0% utraty prędkości!):\n"
            "• Przełącza podpory na Tree Strong z 2 ściankami gałęzi (tree_support_wall_count=2), grubszą średnicą gałęzi 3 mm, kątem rozszerzania 6° oraz szerokim kołnierzem Brim 8 mm przy płycie.\n"
            "• Zamienia kolizyjne wypełnienie (Grid/Cubic) na bezkolizyjny Gyroid oraz włącza omijanie ścian (reduce_crossing_wall=1) i Spiral Lift Z-Hop 0.6 mm.\n"
            "• ZACHOWUJE 100% pełnej prędkości i przyspieszeń — eliminuje łamanie gałęzi geometrią i torem jazdy dyszy zamiast spowalniania wydruku!\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Na gotowych plikach .3mf z MakerWorlda (wszystkie 124 profile SpoolPilot mają tę ochronę już wbudowaną domyślnie!).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Działa na plikach projektowych .3mf (wymaga ponownego pocięcia w Bambu Studio). Umyj płytę PEI ciepłą wodą z płynem do naczyń i ustaw wysoki model wzdłuż osi Y!"
        ),
        badge="Anti-Knock",
        supports_gcode=False,
        watch_out="Działa na .3mf z MakerWorlda (0% zwalniania prędkości); wszystkie 124 profile SpoolPilot mają tę ochronę już wbudowaną fabrycznie!",
    ),
    Preset(
        id="zhop_miniatures_02",
        name="Z-Hop Miniatury / Dysza 0.2 mm (0.2 mm Spiral)",
        category="Jakość & Cisza",
        icon="🔬",
        short_desc="Delikatny Spiral Lift 0.2 mm (powyżej 0.16 mm) — precyzyjny Z-Hop pod dyszę 0.2 mm, miniatury i drobne napisy.",
        details=(
            "CO ROBI:\n"
            "• Ustawia precyzyjny, niski skok z_hop=0.2 mm w trybie Spiral Lift (powyżej 0.16 mm).\n"
            "• Przy cienkich warstwach (0.06–0.12 mm) 0.2 mm daje pełne 2–3 warstwy prześwitu bez zaciągania nitek na mikro-detalach.\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Figurki RPG/miniaturki, biżuteria, drobne napisy, breloki i wszystkie wydruki na dyszy 0.2 mm lub warstwach ≤0.12 mm.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Do grubych warstw (0.24–0.30 mm) na dyszy 0.4–0.8 mm 0.2 mm może być za niskie — tam użyj 0.4–0.6 mm."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        watch_out="Dedykowany do dyszy 0.2 mm i cienkich warstw ≤0.12 mm (dla grubych warstw ≥0.24 mm wybierz 0.4–0.6 mm).",
    ),
    Preset(
        id="zhop_custom",
        name="Z-Hop Własna wysokość (mm)",
        category="Jakość & Cisza",
        icon="🎯",
        short_desc="Wpisz własną dokładną wysokość Z-Hop (0.0 – 2.0 mm) w panelu bocznym.",
        details=(
            "CO ROBI:\n"
            "• Ustawia z_hop dokładnie na wpisaną wartość w milimetrach (bezpieczny zakres 0.0 – 2.0 mm, domyślnie 0.6 mm).\n"
            "• Dla wartości > 0 mm automatycznie włącza tryb Spiral Lift oraz pomijanie 1. warstwy (retract_lift_above=0.2 mm).\n\n"
            "📌 KIEDY UŻYWAĆ:\n"
            "• Gdy potrzebujesz konkretnej niestandardowej wysokości (np. 0.5 mm, 0.7 mm, 1.0 mm lub 1.2 mm pod gruby PETG / dyszę 0.6–0.8 mm).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Wpisz wartość w mm w polu parametru po zaznaczeniu presetu (np. 0.6)."
        ),
        badge="AMS Safe",
        supports_gcode=False,
        requires_param="zhop_mm",
        default_param="0.6",
        watch_out="Zakres bezpieczny 0.0–2.0 mm; wpisz dokładną wartość w polu parametru po zaznaczeniu presetu.",
    ),

    # --- KONIEC & AUTOMATYZACJA ---
    Preset(
        id="keep_bed_warm",
        name="Utrzymaj ciepły stół (55°C)",
        category="Koniec & Automatyzacja",
        icon="♨️",
        short_desc="Nie wyłącza grzania stołu po druku (szybki kolejny start).",
        details="Zamiast M140 S0 na końcu druku utrzymuje stół na 55°C, żeby od razu puścić kolejny model.",
        badge="AMS Safe",
    ),
    Preset(
        id="present_print",
        name="Prezentacja wydruku (Stół do przodu)",
        category="Koniec & Automatyzacja",
        icon="📤",
        short_desc="Wyjeżdża stołem maksymalnie do przodu i podnosi głowicę.",
        details="Na końcu wydruku wysuwa stół na Y180 (w A1 mini max do przodu) i czytelnie odsuwa karetkę.",
        badge="AMS Safe",
    ),
    Preset(
        id="auto_eject_cool",
        name="Auto-Eject (Miękki zrzut M17 Y0.3 po ostygnięciu)",
        category="Koniec & Automatyzacja",
        icon="🔄",
        short_desc="Chłodzi stół 7 min, obniża moc silnika Y do 30% (M17 Y0.3 — odpuści przy oporze!) i delikatnie zsuwa model.",
        details=(
            "CO ROBI:\n"
            "• Wyłącza grzanie (M104 S0, M140 S0) i chłodzi 7 min wentylatorem 100% (bez błędu M190 R!).\n"
            "• Sprawdza potrójną blokadę kolizji: wysokość < 120 mm, brak trybu 'by object' ORAZ wolne miejsce z tyłu płyty (<= 135 mm A1 mini / <= 211 mm A1), żeby nie zjechać dyszą w model!\n"
            "• Obniża prąd silnika osi Y do 30% (M17 Y0.3) i pcha powoli (F1200) w środku modelu: jeśli PLA odskoczyło — zsunie je; jeśli trzyma — silnik miękko przeskoczy krokami i 'odpuści' zamiast wygiąć dyszę!\n"
            "• Po ruchu podnosi NAJPIERW oś Z (+20 mm nad model), przywraca moc (M17 R), bazuje oś Y (G28 Y) i parkuje.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Stosuj WYŁĄCZNIE do małych, prostych modeli z PLA na Textured PEI (gdzie PLA samo puszcza po wystygnięciu).\n"
            "• NIE używaj z płytą SuperTack ani przy PETG — nawet przy 30% mocy zatrzask przedniej osłonki A1 może puścić na przyklejonym modelu!"
        ),
        badge="Uwaga",
        watch_out="Miękki bezpiecznik M17 Y0.3 + blokada tyłu stołu + G28 Y — tylko do luźnego PLA na Textured PEI (nigdy SuperTack / PETG!).",
    ),
    Preset(
        id="anti_ooze_clean_tip",
        name="Anty-nitka: czyszczenie końcówki dyszy po druku",
        category="Koniec & Automatyzacja",
        icon="🧼",
        short_desc="Bezpieczna retrakcja -3 mm nad zsypem (łącznie -4.8 mm), szybki 6 s przedmuch (M104 S0 + M400 P6000) i 3× strząśnięcie.",
        details=(
            "CO ROBI:\n"
            "• Nad modelem robi szybką retrakcję -1.8 mm (F3600), a następnie nad zsypem (X-13.5 / X-48.2) bezpiecznie zdejmuje ciśnienie (-3 mm @ F600, łącznie -4.8 mm) tuż PRZED cięciem AMS (M620/T255) — filament pozostaje w gorącej strefie topnienia (bez wciągania w zimny heatbreak!).\n"
            "• Po cofnięciu filamentu (M621 S255) lub bez AMS unload (-3 mm) natychmiast wyłącza grzałkę (M104 S0 — bez długiego czekania M109 S140!), robi krótki 6-sekundowy przedmuch 100% (M400 P6000), wyłącza nawiew i wykonuje 3× strzał wycieraczką (zabezpieczony przed wysokimi modelami i trybem 'by object').\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• W 100% bezpieczne dla hotendu i AMS Lite — łączna retrakcja -4.8 mm nie tworzy zgrubienia (grzybka) w heatbreaku nawet na PLA Silk, Matte i w trybie bez AMS.\n"
            "• Działa zarówno z cofaniem do AMS, jak i bez niego (tryb seryjny), bez głośnego, kilkuminutowego wycia wentylatora nad wycieraczką."
        ),
        badge="AMS Safe",
        watch_out="Eliminuje zwisającą nitkę w 6 s (M104 S0 + M400 P6000 + 3× wycieraczka, bez blokującego M109 S140 i z blokadą kolizji dla wysokich modeli).",
    ),
    Preset(
        id="pause_at_layer",
        name="Pauza na zmianę koloru / magnes",
        category="Koniec & Automatyzacja",
        icon="⏸️",
        short_desc="Wstawia pauzę Bambu (M400 U1) na wybranej warstwie.",
        details=(
            "CO ROBI:\n"
            "• Wstrzykuje natywną pauzę Bambu Lab (M400 U1) dokładnie na wskazanej warstwie — drukarka bezpiecznie odjeżdża, utrzymuje temperaturę stołu i czeka na wznowienie.\n"
            "• Idealne do wkładania magnesów, nakrętek M3/M4 lub ręcznej zmiany koloru bez AMS.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Wpisz numer warstwy w panelu bocznym (sprawdź w podglądzie Bambu Studio warstwę tuż PRZED przykryciem wnęki na magnes!)."
        ),
        badge="G-code",
        requires_param="pause_layer",
        default_param="20",
        watch_out="Upewnij się w podglądzie slicera, że wybrałeś dokładną warstwę tuż przed przykryciem magnesu.",
    ),
    Preset(
        id="melody_short_beep",
        name="Melodia końca: 🔉 Krótkie 'Pip' (0.3s)",
        category="Koniec & Automatyzacja",
        icon="🔉",
        short_desc="Zastępuje długą melodię końcową subtelnym, pojedynczym piknięciem.",
        details="CO ROBI:\n• Podmienia fabryczną melodię M1006 w End G-code na krótkie, eleganckie piknięcie (~0.2 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Dyskretne — z innego pokoju za zamkniętymi drzwiami może być słabo słyszalne.",
        badge="AMS Safe",
        watch_out="Krótkie i ciche — idealne do biura i wieczornego drukowania.",
    ),
    Preset(
        id="melody_triple_alert",
        name="Melodia końca: 🔔 Potrójne 'Pip-Pip-Pip'",
        category="Koniec & Automatyzacja",
        icon="🔔",
        short_desc="Wyraźny, krótki potrójny sygnał gotowości (słychać z drugiego pokoju!).",
        details="CO ROBI:\n• Podmienia fabryczną melodię końcową M1006 na 3 wyraźne, rytmiczne piknięcia z podbitą ostatnią nutą (~1 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Głośność 100% — na wydruki nocne wybierz Cisza lub Zen Gong.",
        badge="AMS Safe",
        watch_out="Wyraźne i krótkie (~1 s) — dobrze słyszalne z innego pokoju.",
    ),
    Preset(
        id="melody_zen_gong",
        name="Melodia końca: 🧘 Cichy 'Zen Gong' (spokojny)",
        category="Koniec & Automatyzacja",
        icon="🧘",
        short_desc="Miękki, niski, relaksujący akord gongu (55% głośności) — miły wieczorem.",
        details="CO ROBI:\n• Podmienia melodię M1006 na spokojny, niski, łagodny trójdźwięk (C4→G4→C5) o obniżonej głośności L50–55.\n\n⚠️ NA CO UWAŻAĆ:\n• Specjalnie przyciszony, żeby nie straszyć domowników wieczorem.",
        badge="AMS Safe",
        watch_out="Przyciszony (L55) i miękki — świetny na wieczorne wydruki.",
    ),
    Preset(
        id="melody_mario",
        name="Melodia końca: 🍄 Super Mario Bros",
        category="Koniec & Automatyzacja",
        icon="🍄",
        short_desc="Drukarka gra motyw Super Mario Bros (M1006) po skończeniu wydruku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 w End G-code na kultowy dżingiel Super Mario Bros (natywne nuty M1006 dla głośnika A1/A1 mini).\n\n⚠️ NA CO UWAŻAĆ:\n• Pełna głośność (L100) — na nocne wydruki lepiej wybrać Mute lub Zen Gong.",
        badge="AMS Safe",
        watch_out="Głośność 100% (~2.5 s) — kliknij 🔊 Odsłuch na karcie, żeby posłuchać przed wgraniem!",
    ),
    Preset(
        id="melody_starwars",
        name="Melodia końca: ⚔️ Star Wars – Imperial March",
        category="Koniec & Automatyzacja",
        icon="⚔️",
        short_desc="Drukarka gra Marsz Imperialny ze Star Wars po zakończeniu druku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 w End G-code na mroczny Marsz Imperialny (natywne nuty M1006 dla A1/A1 mini).\n\n⚠️ NA CO UWAŻAĆ:\n• Pełna głośność (~3.5 s) — świetne do czarnych wydruków technicznych.",
        badge="AMS Safe",
        watch_out="Głośność 100% (~3.5 s) — odsłuchaj przyciskiem 🔊 na karcie.",
    ),
    Preset(
        id="melody_tetris",
        name="Melodia końca: 🧱 Tetris (Korobeiniki)",
        category="Koniec & Automatyzacja",
        icon="🧱",
        short_desc="Energiczna klasyczna melodia z Tetrisa (M1006) na koniec wydruku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na kultowy motyw z Tetrisa (~3.5 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Żywa i głośna (L100) — idealna na wydruki w dzień.",
        badge="AMS Safe",
        watch_out="Energiczna melodia dzienna (~3.5 s) — przetestuj przyciskiem 🔊 Odsłuch!",
    ),
    Preset(
        id="melody_zelda",
        name="Melodia końca: 🗡️ Zelda – Secret Found",
        category="Koniec & Automatyzacja",
        icon="🗡️",
        short_desc="Krótki, magiczny dżingiel odkrycia sekretu z Zeldy (~1.5 s)!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na legendarny krótki dżingiel odkrycia skarbu/sekretu z The Legend of Zelda (~1.5 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Krótki, przyjemny i nie męczy uszu przy częstych wydrukach.",
        badge="AMS Safe",
        watch_out="Krótki (~1.5 s), bardzo przyjemny sygnał zakończenia.",
    ),
    Preset(
        id="melody_nokia",
        name="Melodia końca: 📱 Nokia Ringtone (Klasyk)",
        category="Koniec & Automatyzacja",
        icon="📱",
        short_desc="Nieśmiertelny dzwonek Nokii (M1006) — wszyscy w domu od razu usłyszą!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na klasyczny dzwonek Nokia Tune (~2.5 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Wysokie, bardzo donośne nuty — świetnie przebijają się przez zamknięte drzwi.",
        badge="AMS Safe",
        watch_out="Bardzo donośny, wysoki ton (~2.5 s) — idealny, gdy nie chcesz przegapić końca druku.",
    ),
    Preset(
        id="melody_mission_impossible",
        name="Melodia końca: 🕵️ Mission Impossible",
        category="Koniec & Automatyzacja",
        icon="🕵️",
        short_desc="Szpiegowski motyw Mission Impossible (M1006) po udanym wydruku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na rytmiczny motyw Mission Impossible (~3 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Pełna głośność (L100) — świetny do trudnych wydruków bez podpór.",
        badge="AMS Safe",
        watch_out="Rytmiczny, donośny motyw (~3 s) — sprawdź przyciskiem 🔊 Odsłuch.",
    ),
    Preset(
        id="melody_harry_potter",
        name="Melodia końca: ⚡ Harry Potter (Hedwig's Theme)",
        category="Koniec & Automatyzacja",
        icon="⚡",
        short_desc="Magiczny motyw z Harry'ego Pottera (M1006) na zakończenie wydruku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na znany temat przewodni z Harry'ego Pottera (~3.5 s, głośność 90–95%).\n\n⚠️ NA CO UWAŻAĆ:\n• Dłuższa melodia (~3.5 s), przyjemna i melodyjna.",
        badge="AMS Safe",
        watch_out="Spokojniejsza niż Nokia/Mario (~3.5 s) — odsłuchaj na karcie.",
    ),
    Preset(
        id="melody_pacman",
        name="Melodia końca: 🎮 Pac-Man Start",
        category="Koniec & Automatyzacja",
        icon="🎮",
        short_desc="Retro dżingiel z automatu Pac-Man (M1006) na koniec druku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na kultowy arcade'owy dżingiel Pac-Mana (~2.5 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Szybkie, skoczne nuty na pełnej głośności.",
        badge="AMS Safe",
        watch_out="Żywy sygnał retro (~2.5 s).",
    ),
    Preset(
        id="melody_victory_fanfare",
        name="Melodia końca: 🏆 Fanfara Zwycięstwa (FF Victory)",
        category="Koniec & Automatyzacja",
        icon="🏆",
        short_desc="Triumfalna fanfara zwycięstwa (Ta-ta-ta-TAAA!) na wielki finał druku!",
        details="CO ROBI:\n• Podmienia melodię końcową M1006 na legendarną fanfarę zwycięstwa z Final Fantasy (~2.5 s).\n\n⚠️ NA CO UWAŻAĆ:\n• Głośna i uroczysta — najlepsza nagroda po wielogodzinnym projekcie!",
        badge="AMS Safe",
        watch_out="Triumfalna, głośna fanfara (~2.5 s).",
    ),
    Preset(
        id="wait_bed_cool_39",
        name="Chłodzenie stołu do ~39°C (5 min, bezpieczne bez M190 R!)",
        category="Koniec & Automatyzacja",
        icon="❄️",
        short_desc="Aktywnie studzi model i płytę +10 mm nad wydrukiem przez 5 min (300 s, ~39°C) z omiataniem 5 punktów.",
        details=(
            "CO ROBI:\n"
            "• Wyłącza grzałki (M104 S0, M140 S0), podnosi Z na +15 mm NAD najwyższą warstwę, ustawia wentylator +10 mm nad wydrukiem i omiata 5 punktów nadmuchem 100% przez 5 min (300 s — stół A1 mini schodzi z 65–70°C do ok. 38–39°C!).\n"
            "• NIE używa komendy M190 R (która na firmware A1/A1 mini wywoływała fałszywy błąd HMS limitu stołu!).\n"
            "• Pełna ochrona przed kolizją: dla skrajnie wysokich wydruków pod sam sufit (>175 mm na A1 mini / >251 mm na A1, gdzie brakuje już 5 mm luzu) lub trybu Print by Object NIE wlatuje nad stół — podnosi Z na maksimum i dmucha bezpiecznie z boku.\n"
            "• Jeśli zaznaczysz razem z 'Szybkie chłodzenie 90 s', NIE sumują się — wykonuje się jeden cykl 300 s.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Dopiero po wystudzeniu drukarka parkuje na bok, gra melodię i wysyła powiadomienie 'Gotowe!' — zdejmujesz PETG/PLA bezpiecznie bez wyginania."
        ),
        badge="AMS Safe",
        watch_out="100% ochrona przed kolizją (A1 i A1 mini, zero błędów HMS); wydłuża końcówkę o 5 min (300 s) mocnego nadmuchu +10 mm.",
    ),
    Preset(
        id="post_print_fan_cool_90s",
        name="Szybkie chłodzenie wydruku (90 s wentylator 100%)",
        category="Koniec & Automatyzacja",
        icon="💨",
        short_desc="Krótka wersja (90 s) aktywnego chłodzenia +10 mm NAD modelem — szybko utwardza wydruk bez czekania na stół.",
        details=(
            "CO ROBI:\n"
            "• To krótszy wariant (90 s zamiast 5 min) tego samego bezpiecznego chłodzenia nad modelem.\n"
            "• Podnosi Z na +15 mm NAD najwyższą warstwę, ustawia wentylator +10 mm nad wydrukiem i omiata model nadmuchem 100% (M106 P1 S255) przez 90 sekund, po czym podnosi Z i parkuje na bok.\n"
            "• Dla skrajnie wysokich wydruków pod sam sufit (>175 mm / >251 mm) lub Print by Object podnosi Z na maksimum i dmucha z boku (zero ryzyka kolizji).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Nie musisz łączyć z 'Chłodzenie do ~39°C' — jeśli włączysz oba naraz, i tak wygra dłuższy czas (300 s)."
        ),
        badge="AMS Safe",
        watch_out="Krótka wersja (90 s) mocnego nadmuchu +10 mm nad modelem; pełna ochrona kolizji dla A1 i A1 mini.",
    ),
    Preset(
        id="slow_anneal_cooldown",
        name="Powolne stygnięcie Anti-Warp (55°C → chłodzenie)",
        category="Koniec & Automatyzacja",
        icon="🌡️",
        short_desc="Stopniowe studzenie stołu (2 min na 55°C, potem 3 min bez gwałtownego szoku) — zero wypaczania PETG.",
        details=(
            "CO ROBI:\n"
            "• Zamiast gwałtownego skoku termicznego ustawia łagodnie M140 S55 (bez błędogennego M190 R!) i trzyma płytę 2 minuty na 55°C (G4 S120), a potem wyłącza stół (M140 S0) i daje 3 minuty spokojnego stygnięcia.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Wydłuża zakończenie o ~5 minut, ale mocno redukuje naprężenia i podwijanie grubych technicznych części z PETG Basic.\n"
            "• W 100% wolne od błędu HMS limitu stołu (nie używa M190 R!)."
        ),
        badge="AMS Safe",
        watch_out="Redukuje naprężenia i wyginanie grubych modeli z PETG Basic (~5 min spokojnego studzenia, zero błędów HMS).",
    ),
    Preset(
        id="cool_park_center_mqtt",
        name="❄️💨 Omiataj +10 mm nad modelem do zadanej °C (LAN MQTT)",
        category="Koniec & Automatyzacja",
        icon="❄️",
        short_desc="Ustawia nawiew 100% dokładnie +10 mm nad modelem i jeździ nad nim przez LAN MQTT aż stół ostygnie do zadanej °C, potem sam odjeżdża i wysuwa stół!",
        details=(
            "CO ROBI:\n"
            "• Najpierw bezpiecznie podnosi oś Z (+15 mm), ustawia głowicę i pierścieniowy kanał nawiewu dokładnie nad środkiem wydruku, schodzi na +10 mm (1 cm) nad najwyższą warstwę i włącza nadmuch 100% (M106 P1 S255).\n"
            "• Zostawia włączone silniki i przekazuje do SpoolPilot dokładny obrys wydruku — SpoolPilot po LAN MQTT płynnie omiata nawiewem nad całym modelem (F900) aż stół osiągnie dokładnie zadaną temperaturę (np. 35°C)!\n"
            "• Po ostygnięciu SpoolPilot sam wyłącza wentylator (M106 P1 S0), podnosi Z, odjeżdża głowicą na bok, wysuwa stół do przodu do zdjęcia modelu, wyłącza silniki (M18) i wysyła powiadomienie!\n\n"
            "🛡️ BEZPIECZEŃSTWO KOLIZJI:\n"
            "• W 100% zablokowane przy druku 'by object' (print_sequence != \"by object\") oraz przy modelach powyżej sufitu bezpieczeństwa (max_z - 5 mm: 175 mm A1 mini / 251 mm A1 / 245 mm CoreXY) — wtedy wyłącza silniki M18 i chłodzi bezpiecznie samym wentylatorem.\n"
            "• Pętla omiatania NIGDY nie rusza osi Z w dół i ma twardy bezpiecznik 25 minut."
        ),
        badge="AMS Safe",
        watch_out="Omiata +10 mm nad modelem do dokładnej °C stołu (blokada 'by object' i sufitu Z). Po ostygnięciu sam wysuwa stół i wyłącza silniki.",
    ),
    Preset(
        id="end_lamp_blink_signal",
        name="Sygnał wizualny: 3× mrugnięcie LED",
        category="Koniec & Automatyzacja",
        icon="💡",
        short_desc="Mruga 3× diodą LED kamery przez SpoolPilot LAN MQTT (A1/A1 mini/P1S) oraz lampką M960 na X1C!",
        details=(
            "CO ROBI:\n"
            "• Na Bambu Lab A1 / A1 mini / P1S firmware ignoruje komendę G-code M960 S5 — dlatego SpoolPilot wykrywa ten znacznik w pliku .3mf i automatycznie 3× mruga fizyczną diodą kamery przez LAN MQTT (ledctrl) po zakończeniu wydruku!\n"
            "• Na X1 / X1C / X1E dodatkowo miga podświetlanym logo głowicy bezpośrednio w G-code (M960 S5 P0/P1 + M400 P450).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Po zakończeniu mrugania przywraca pierwotny stan lampki. Aby działało także na fabrycznych profilach bez edycji G-code, włącz opcję w Ustawienia → Warsztat."
        ),
        badge="AMS Safe",
        watch_out="Działa na A1/A1 mini/P1S (przez SpoolPilot LAN MQTT) oraz X1C (M960) — trwa ~2.7 s.",
    ),
    Preset(
        id="end_showcase_pose",
        name="Poza Foto / Podgląd kamery (Y180 + Lampka)",
        category="Koniec & Automatyzacja",
        icon="📸",
        short_desc="Wysuwa stół do przodu (Y180), parkuje głowicę na boku (X-13) i zapala lampkę do zdjęcia.",
        details=(
            "CO ROBI:\n"
            "• Parkuje głowicę całkowicie poza kadrem (X-13), wysuwa stół maksymalnie do przodu (Y180) i zapala lampkę M960 S5 P1 dla wyraźnego podglądu gotowego wydruku w Bambu Handy.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Upewnij się, że przed drukarką jest wolne miejsce na pełny wyjazd stołu (Y180)."
        ),
        badge="AMS Safe",
        watch_out="Upewnij się, że przed drukarką jest miejsce na pełny wyjazd stołu do przodu (Y180).",
    ),

    # --- FILAMENTY (TUNED & POZIOMY BEZPIECZEŃSTWA) ---

    # ================= PLA BASIC (4 POZIOMY) =================
    Preset(
        id="pla_basic_ultra_safe",
        name="PLA Basic [1/4]: Ultra Bezpieczny / Jakość (18 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🛡️",
        short_desc="215°C, 18 mm³/s, nawiew 60–100%, slow_down 6s/30 mm/s — idealne ścianki i zero zatorów.",
        details=(
            "CO ROBI:\n"
            "• Najbezpieczniejszy profil pod Bambu PLA Basic: 215°C, spokojny limit przepływu 18 mm³/s, flow 0.98.\n"
            "• Mocne chłodzenie 60–100% (nawisy 100% już od 20%), zwolnienie małych warstw 6s / 30 mm/s, stół 65→60°C.\n"
            "• Idealny na skomplikowane figurki, długie nocne wydruki bez nadzoru i ostre detale.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Wydruk dużych brył będzie o ok. 15–25% wolniejszy niż w profilu Codzienny Tuned.\n"
            "• W chłodnym pokoju (<18°C) wysoki nawiew może podwijać ostre rogi — włącz wtedy Brim.\n"
            "• Przy 215°C wytrzymałość międzywarstwowa (Z) jest minimalnie niższa niż przy 225°C."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Wolniejszy o ~15–25% na dużych modelach; w zimnym pokoju (<18°C) dodaj Brim.",
        sub_group="PLA Basic",
    ),
    Preset(
        id="tuned_pla_basic",
        name="PLA Basic [2/4]: Codzienny Tuned (23 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🟢",
        short_desc="Złoty środek: 225°C, 23 mm³/s, flow 0.98, nawiew 50–100%, stół 65→62°C.",
        details=(
            "CO ROBI:\n"
            "• Najlepszy codzienny profil Bambu PLA Basic dla A1/A1 mini: 225°C, bezpieczne 23 mm³/s, flow 0.98.\n"
            "• Chłodzenie 50–100% (nawisy od 25%), szybsze małe detale (slow_down 4s / 45 mm/s).\n"
            "• Stół 65°C na 1. warstwie i 62°C dalej (Textured PEI) + skalibrowane Smooth PEI (60°C) i SuperTack/Cool (45°C) — zero odwijania rogów na otwartej ramie A1.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Na bardzo cienkich iglicach/antenkach (warstwa <3s) może lekko podtapiać czubek — tam lepiej użyć 'Ultra Bezpieczny'.\n"
            "• Jeśli drukujesz tanim niemarkowym PLA z bardzo niską temp. topnienia, sprawdź czy nie nitkuje przy 225°C."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="100% bezpieczny na co dzień; jedynie na cieniutkich szpilkach (<3s/warstwa) lepiej użyć Ultra Bezpieczny.",
        sub_group="PLA Basic",
    ),
    Preset(
        id="pla_basic_fast_sport",
        name="PLA Basic [3/4]: Szybki / Mniej Bezpieczny (24 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🟠",
        short_desc="232°C, podbite 24 mm³/s, nawiew 70–100%, slow_down 3s/60 mm/s — wyraźnie szybszy druk.",
        details=(
            "CO ROBI:\n"
            "• Wyciąga wysoki, realny dla A1/A1 mini przepływ 24 mm³/s przy podbitej temperaturze 232°C, żeby standardowy hotend nadążył z topieniem.\n"
            "• Podnosi chłodzenie do 70–100% (nawisy od 20%) i przyspiesza małe warstwy (3s / 60 mm/s).\n"
            "• Świetny do szybkich prototypów, pudełek i grubych warstw 0.24–0.28 mm.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Blisko granicy topienia dyszy 0.4 mm — stosuj TYLKO oryginalne Bambu PLA Basic lub PLA High-Speed!\n"
            "• Tanie/zwykłe PLA albo wilgotna szpula mogą zacząć przeskakiwać (klikać) na ekstruderze.\n"
            "• Przy 232°C wydruk ma większy połysk, a na drobnych detalach i przeskokach może pojawić się lekkie nitkowanie."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="Blisko granicy dyszy 0.4 mm! Tylko suche Bambu PLA Basic/HS — na zwykłym PLA może klikać ekstruder.",
        sub_group="PLA Basic",
    ),
    Preset(
        id="pla_basic_turbo_limit",
        name="PLA Basic [4/4]: Turbo Limit / Speed (25 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🔴",
        short_desc="238°C, realny limit hotendu 25 mm³/s, nawiew 80–100%, slow_down 2s/80 mm/s (SpeedBenchy).",
        details=(
            "CO ROBI:\n"
            "• Realna górna granica topienia zwykłej dyszy 0.4 mm w A1/A1 mini: 25 mm³/s @ 238°C bez klikania ekstrudera.\n"
            "• Minimalne spowalnianie detali (2s / 80 mm/s) i agresywne chłodzenie 80–100%.\n"
            "• Stworzony do SpeedBenchy, szybkich przymiarek i testów na warstwach 0.24–0.28 mm.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• NA GRANICY ZATKANIA / POŚLIZGU EKSTRUDERA! Nie puszczaj długich wielogodzinnych wydruków bez nadzoru!\n"
            "• Jeśli usłyszysz klikanie ekstrudera lub zobaczysz matowe, poszarpane niedolania — natychmiast zmniejsz prędkość na ekranie do 50% (Silent).\n"
            "• Zwiększone nitkowanie, połysk i słabsza ostrość bardzo drobnych detali.\n"
            "• ZAKAZ używania na PLA Matte, PLA Silk ani tanim Generic PLA (zatkasz dyszę!)."
        ),
        badge="🔴 Ryzyko / Limit",
        supports_gcode=False,
        watch_out="LIMIT DYSZY! Obserwuj druk (klikanie = zwolnij do 50%). Wyłącznie do krótkich testów z suchym PLA Basic!",
        sub_group="PLA Basic",
    ),

    # ================= PLA MATTE (4 POZIOMY) =================
    Preset(
        id="pla_matte_safe_matte",
        name="PLA Matte [1/4]: Bezpieczny / Idealny Mat (16 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🛡️",
        short_desc="215°C, 16 mm³/s, flow 0.97, nawiew 55–100% — najrówniejszy głęboki mat bez pasów połysku.",
        details=(
            "CO ROBI:\n"
            "• Bardzo bezpieczny profil pod figurki i dekoracje z PLA Matte: 215°C, spokojne 16 mm³/s, flow 0.97.\n"
            "• Stały niski przepływ i chłodzenie 55–100% zapewniają głęboki, kredowy mat bez błyszczących prążków.\n"
            "• Zero ryzyka zatykania dyszy przez mineralne dodatki matujące.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• PLA Matte z natury ma 2x słabsze spajanie warstw Z niż PLA Basic, a przy 215°C jest jeszcze bardziej kruche!\n"
            "• Idealny na ozdoby, doniczki, figurki — NIE drukuj z niego uchwytów, haków ani części pod obciążeniem."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Piękny głęboki mat, ale kruche warstwy Z — tylko do dekoracji i figurek, nie do części obciążonych.",
        sub_group="PLA Matte",
    ),
    Preset(
        id="tuned_pla_matte",
        name="PLA Matte [2/4]: Codzienny Tuned (22 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🎨",
        short_desc="Złoty środek: 225°C, flow 0.97, 22 mm³/s, nawiew 45–90% — mocniejsze warstwy i ładny mat.",
        details=(
            "CO ROBI:\n"
            "• Podnosi temperaturę do 225°C i łagodzi nawiew bazowy (45–90%, nawisy 100% od 25%), żeby zauważalnie poprawić słabe warstwy Z w PLA Matte.\n"
            "• Zostaje przy bezpiecznym fabrycznym 22 mm³/s z dużym zapasem termicznym i flow 0.97 (bez nadlewu na rogach).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Na bardzo wolnych lub drobnych elementach 225°C może nadać delikatny półmat (lekką satynę).\n"
            "• Mimo wzmocnienia warstw Z, cienkie pionowe kołki nadal będą słabsze niż w PLA Basic."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Złoty środek dla Matte; na bardzo małych elementach może być lekko satynowy zamiast kredowego matu.",
        sub_group="PLA Matte",
    ),
    Preset(
        id="pla_matte_strong_z",
        name="PLA Matte [3/4]: Mocne Warstwy Z (Ciepły, 20 mm³/s)",
        category="Filamenty (Tuned)",
        icon="💪",
        short_desc="232°C, 20 mm³/s, flow 0.98, łagodny nawiew 30–65% — maksymalna trwałość części z Matte.",
        details=(
            "CO ROBI:\n"
            "• Specjalny profil do użytkowych/funkcjonalnych modeli z PLA Matte (organizery, zatrzaski, osłony).\n"
            "• Wyższa temperatura 232°C i obniżony bazowy nawiew 30–65% (nawisy nadal 100% od 25%) mocno zgrzewają warstwy.\n"
            "• Ogranicza przepływ do 20 mm³/s, aby każdy milimetr plastiku był dobrze dogrzany.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Powierzchnia straci część głębokiego matu i stanie się lekko satynowa.\n"
            "• Mniejszy nawiew bazowy oznacza gorsze strome nawisy bez podpór i delikatnie większe ryzyko nitkowania."
        ),
        badge="🟡 Ostrożnie",
        supports_gcode=False,
        watch_out="Powierzchnia robi się lekko satynowa; słabsze strome nawisy bez podpór z powodu mniejszego nawiewu.",
        sub_group="PLA Matte",
    ),
    Preset(
        id="pla_matte_fast_risk",
        name="PLA Matte [4/4]: Szybki / Mniej Bezpieczny (23 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🟠",
        short_desc="235°C, podbite 23 mm³/s, nawiew 65–100%, slow_down 3s/55 mm/s — szybkie pudełka z Matte.",
        details=(
            "CO ROBI:\n"
            "• Podnosi limit PLA Matte do realnego 23 mm³/s @ 235°C i przyspiesza detale (3s / 55 mm/s).\n"
            "• Skraca czas druku dużych prostych brył (np. pojemniki Gridfinity) o ok. 12–18% bez zatykania dyszy.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• PLA Matte zawiera mineralne wypełniacze matujące — powyżej 23 mm³/s ZNACZNIE łatwiej o częściowe przytkanie dyszy lub matowe niedolania niż w PLA Basic!\n"
            "• Gwałtowne skoki prędkości stworzą widoczne poziome 'pasy połysku' na ściankach.\n"
            "• Stosuj wyłącznie na suchy, oryginalny Bambu PLA Matte i proste modele bez gęstych retrakcji."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="Wypełniacze Matte łatwo przytykają dyszę powyżej 23 mm³/s! Możliwe pasy połysku — tylko proste bryły i sucha szpula.",
        sub_group="PLA Matte",
    ),

    # ================= PETG BASIC (4 POZIOMY) =================
    Preset(
        id="petg_basic_ultra_safe",
        name="PETG Basic [1/4]: Ultra Bezpieczny / Zero Nitek (11 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🛡️",
        short_desc="245→248°C, spokojne 11 mm³/s, nawiew 20–45%, retrakcja 0.7 + Wipe 1.8 + Spiral Lift.",
        details=(
            "CO ROBI:\n"
            "• Maksymalnie czysty i bezawaryjny profil dla Bambu PETG Basic: 245→248°C, bardzo bezpieczne 11 mm³/s, flow 0.94.\n"
            "• Agresywne anty-nitkowanie: retrakcja 0.7 mm, Wipe 1.8 mm, Spiral Lift, zero nawiewu na pierwszych 3 warstwach.\n"
            "• Eliminuje przyklejanie się PETG do dyszy (gluty na dyszy) i podwijanie na pierwszej warstwie.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Zauważalnie wolniejszy druk niż w profilach 14–16.5 mm³/s.\n"
            "• PETG MUSI być wysuszony! Mokra szpula będzie strzelać parą i robić pajęczynę nawet przy 11 mm³/s.\n"
            "• Na gładkiej płycie PEI zawsze użyj kleju w sztyfcie (na Textured PEI bez kleju — zdejmuj dopiero po wystygnięciu stołu!)."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Najczystszy, ale wolniejszy. Zawsze wysusz PETG przed drukiem i zdejmuj z płyty dopiero po ostygnięciu!",
        sub_group="PETG Basic",
    ),
    Preset(
        id="tuned_petg_basic",
        name="PETG Basic [2/4]: Codzienny Tuned (14 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🔷",
        short_desc="Nowe PETG Basic V3.0: 245→250°C, 14 mm³/s, slow_down 6s/25 mm/s, nawisy 80%, Spiral Lift.",
        details=(
            "CO ROBI:\n"
            "• Dostrojony pod odświeżone Bambu PETG Basic V3.0 (nowa formuła: sztywność 75 MPa XY / 56 MPa Z — mocniejsze od PETG HF!, mniej nitkowania, profil fabryczny A1M: 245°C, 13 mm³/s, overhang 50%).\n"
            "• Likwiduje ślimacze 12s/10 mm/s z fabrycznego profilu PETG Basic (→ 6s / 25 mm/s) przy całkowicie bezpiecznym 14 mm³/s @ 250°C.\n"
            "• Podbija chłodzenie nawisów z fabrycznego 50% na 80%, dodaje Wipe 1.5 mm + Spiral Lift przeciw nitkowaniu.\n"
            "• Najlepszy codzienny wybór do większości wydruków z nowego PETG Basic.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• PETG stygnie wolniej niż PLA — przy cienkich pokładach i długich mostach (np. Benchy) nie przesadzaj z prędkością mostów (max 70–90 mm/s).\n"
            "• Przy słabym trzymaniu stołu lub szorowaniu dyszy po 1. warstwie połącz z presetem 'Z-Offset +0.02 mm'."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Świetny na co dzień (nowe PETG Basic V3.0); unikaj szybkich mostów (>90 mm/s), a przy szorowaniu 1. warstwy dodaj Z-Offset +0.02.",
        sub_group="PETG Basic",
    ),
    Preset(
        id="petg_basic_strong",
        name="PETG Basic [3/4]: Pancerny / Wytrzymały (12 mm³/s, 258°C)",
        category="Filamenty (Tuned)",
        icon="💪",
        short_desc="252→258°C, 12 mm³/s, flow 0.96, niski nawiew 10–25% — maksymalna wytrzymałość warstw.",
        details=(
            "CO ROBI:\n"
            "• Profil do obciążonych części mechanicznych (uchwyty, mocowania, zębatki, elementy na zewnątrz / do auta).\n"
            "• Wyższa temperatura 258°C + minimalny nawiew 10–25% (pierwsze 4 warstwy 0%) i flow 0.96 tworzą niemal monolityczny zgrzew między warstwami.\n"
            "• Cieplejszy stół 74→72°C (bezpieczny zapas dla limitu 80°C A1 mini) zapobiega odrywaniu grubych ścianek.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Niski nawiew + 258°C powodują słabsze ostre nawisy/mosty oraz większą skłonność do nitkowania i zaokrąglania małych narożników.\n"
            "• Bardzo mocno klei się do płyty — ABSOLUTNIE czekaj aż stół ostygnie poniżej 35°C przed odrywaniem!\n"
            "• Nie do figurek ani ozdób — to profil czysto inżynieryjny pod siłę."
        ),
        badge="🟡 Ostrożnie",
        supports_gcode=False,
        watch_out="Mocniejszy zgrzew, ale gorsze nawisy i więcej nitek. ZAWSZE czekaj na ostygnięcie płyty przed zdejmowaniem!",
        sub_group="PETG Basic",
    ),
    Preset(
        id="petg_basic_fast_risk",
        name="PETG Basic [4/4]: Szybki / Mniej Bezpieczny (16.5 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🟠",
        short_desc="252→260°C, podbite 16.5 mm³/s, nawiew 35–65% (nawisy 90%), slow_down 4s/35 mm/s.",
        details=(
            "CO ROBI:\n"
            "• Wyciąga górną granicę możliwości zwykłego PETG Basic na A1 mini: 16.5 mm³/s przy 260°C (fabryka ma 13 mm³/s).\n"
            "• Skraca czas druku większych elementów z PETG Basic o ok. 18–25%.\n"
            "• Podnosi nawiew do 35–65% (nawisy 90%), żeby szybkie warstwy zdążyły zastygnąć.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• GRANICA TOPIENIA PETG BASIC na dyszy 0.4 mm! Powyżej 16–17 mm³/s plastik nie nadąża się topić: powierzchnia robi się matowa, warstwy słabe i kruche, a ekstruder może przeskakiwać lub oblepiać dyszę.\n"
            "• Przy 260°C znacznie większa szansa na nitkowanie i 'gluty' na dyszy, jeśli filament nie jest idealnie suchy!\n"
            "• Chcesz drukować PETG szybko (20+ mm³/s) bez ryzyka? Kup Bambu PETG HF zamiast męczyć PETG Basic."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="Granica topienia PETG Basic! Ryzyko słabych matowych warstw, glutów i klikania — tylko idealnie suchy filament!",
        sub_group="PETG Basic",
    ),

    # ================= PETG HF (2 POZIOMY) =================
    Preset(
        id="tuned_petg_hf",
        name="PETG HF [1/2]: Codzienny Tuned (19.5 mm³/s)",
        category="Filamenty (Tuned)",
        icon="💧",
        short_desc="240→248°C, stół 72→70°C, bezpieczne 19.5 mm³/s, 3 warstwy bez nawiewu, Spiral Lift + Wipe 1.5 mm.",
        details=(
            "CO ROBI:\n"
            "• Naprawia zbyt chłodną 1. warstwę fabrycznego PETG HF (230→240°C) przy bezpiecznym 19.5 mm³/s @ 248°C.\n"
            "• Wyłącza nawiew na pierwszych 3 warstwach, włącza Spiral Lift + Wipe 1.5 mm + retrakcję 0.6 mm przeciw nitkowaniu, podnosi min. prędkość detali z 10 do 30 mm/s.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Bambu PETG HF chłonie wilgoć SZYBCIEJ niż zwykłe PETG! Przed drukiem warto wysuszyć szpulę (65°C / 6–8h), inaczej pojawią się dziurki i chropowate ścianki."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="PETG HF chłonie wilgoć bardzo szybko — zawsze susz szpulę, inaczej pojawią się bąble i szorstkie ściany.",
        sub_group="PETG HF",
    ),
    Preset(
        id="petg_hf_fast_risk",
        name="PETG HF [2/2]: Szybki / Mniej Bezpieczny (21 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🟠",
        short_desc="245→258°C, podbite 21 mm³/s, nawiew 35–65% (nawisy 95%), slow_down 4s/40 mm/s.",
        details=(
            "CO ROBI:\n"
            "• Wykorzystuje pełen stabilny potencjał formuły High-Flow na A1/A1 mini: 21 mm³/s @ 258°C — prędkość bliska PLA przy wytrzymałości PETG!\n"
            "• Wyłącza nawiew na pierwszych 3 warstwach, podnosi chłodzenie do 35–65% (nawisy 95%) i przyspiesza detale (4s / 40 mm/s).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• ABSOLUTNIE wymaga wysuszonego PETG HF — wilgotny filament przy 21 mm³/s i 258°C pieni się, strzela i robi dziury w pokładach!\n"
            "• Wyższa temp. i prędkość mogą lekko pogorszyć dokładność wymiarową ciasnych gwintów oraz zwiększyć połysk."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="WYŁĄCZNIE idealnie suchy PETG HF! Wilgotna szpula przy 21 mm³/s i 258°C pieni się i zostawia dziury.",
        sub_group="PETG HF",
    ),

    # ================= POZOSTAŁE FILAMENTY =================
    Preset(
        id="tuned_pla_silk",
        name="PLA Silk / Silk+ (Lustrzany połysk, 12 mm³/s)",
        category="Filamenty (Tuned)",
        icon="✨",
        short_desc="230°C, 12 mm³/s, ściany zewn. 55 mm/s — równy połysk bez matowych pasów.",
        details=(
            "CO ROBI:\n"
            "• Stała niska prędkość zewnętrznych ścian 55 mm/s, 230°C, 12 mm³/s — zapewnia lustrzany, równy połysk na całym modelu.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• PLA Silk ma słabsze warstwy Z niż zwykłe PLA i puchnie po wyjściu z dyszy (die swell) — nie zwiększaj prędkości w trybie Sport!\n"
            "• Czas druku jest wyraźnie dłuższy z powodu wolnych ścian zewnętrznych."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Nie włączaj trybu Sport (124%) — przyspieszenie od razu zniszczy lustrzany połysk i zrobi matowe pasy.",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_generic_pla_hs",
        name="Generic PLA HS (Sunlu / eSUN / Rosa3D, 18 mm³/s)",
        category="Filamenty (Tuned)",
        icon="⚡",
        short_desc="220°C, bezpieczne 18 mm³/s (zamiast 12!), ~35% szybciej na zamiennikach PLA.",
        details=(
            "CO ROBI:\n"
            "• Odblokowuje zdławione fabryczne Generic PLA (12→18 mm³/s @ 220°C) i skraca spowalnianie detali (4s / 40 mm/s).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Starsze, najtańsze PLA (nie-HS) może wymagać +5°C (225°C) przy 18 mm³/s — jeśli ścianki robią się matowe, podbij temperaturę."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Dla najtańszych zamienników PLA sprawdź czy nie matowieją przy 18 mm³/s (w razie czego dodaj +5°C).",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_pla_tough",
        name="PLA Tough / PLA+ (Wytrzymałość Z, 21 mm³/s)",
        category="Filamenty (Tuned)",
        icon="💪",
        short_desc="225°C, 21 mm³/s, łagodniejszy nawiew 40–80% — maksymalna wytrzymałość warstw.",
        details=(
            "CO ROBI:\n"
            "• Idealny pod części mechaniczne z PLA+/Tough: 225°C, łagodniejszy bazowy nawiew 40–80% (nawisy 100%) i bezpieczne 21 mm³/s.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Pamiętaj, że PLA+ nadal mięknie w gorącym aucie (>55°C) — do wysokich temperatur użyj PETG."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Mocne warstwy Z, ale nadal mięknie powyżej ~55°C (do auta/słońca wybierz PETG).",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_pla_wood_marble",
        name="PLA Wood / Marble (Anty-zator, 14 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🪵",
        short_desc="220°C, bezpieczne 14 mm³/s, krótka retrakcja 0.5 mm — zero zatykania włóknami (dysza ≥0.4 mm).",
        details=(
            "CO ROBI:\n"
            "• Obniża flow do 14 mm³/s przy 220°C i skraca retrakcję do 0.5 mm (z Wipe 1 mm), żeby drobiny drewna/marmuru nie czopowały dyszy 0.4 mm.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• NIGDY nie drukuj PLA Wood/Marble przez dyszę 0.2 mm (natychmiastowe zatkanie) — profil celowo obsługuje tylko 0.4/0.6/0.8 mm!\n"
            "• Nie zostawiaj gorącej dyszy (220°C) w bezruchu z PLA Wood — włókna drzewne potrafią się przypalić i zatkać dyszę!\n"
            "• Po długim druku z Wood/Marble przepłucz dyszę zwykłym PLA Basic."
        ),
        badge="🟡 Ostrożnie",
        supports_gcode=False,
        watch_out="Tylko dysza ≥0.4 mm! Nie trzymaj dyszy długo nagrzanej w bezruchu (włókna się przypalają); po druku przepłucz zwykłym PLA.",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_pla_cf",
        name="PLA-CF Karbon (Gładki mat, 15 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🖤",
        short_desc="230°C, 15 mm³/s, flow 0.97, nawiew 50–80% — WYMAGA dyszy hartowanej!",
        details=(
            "CO ROBI:\n"
            "• Profil pod PLA z włóknem węglowym: 230°C, 15 mm³/s, flow 0.97, nawiew 50–80% (nawisy 100%).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• BARDZO ŚCIERNY! Zniszczy fabryczną dyszę ze stali nierdzewnej A1 mini już po 1–2 szpulach — używaj dyszy Hardened Steel (hartowanej)!\n"
            "• Sztywny i kruchy na ostrych łukach rurki PTFE."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="ŚCIERNY! Wymaga dyszy hartowanej (Hardened Steel) — zwykłą stalową A1 mini szybko rozwierci!",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_pla_glow",
        name="PLA Glow (Świecący, 16 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🌟",
        short_desc="225°C, 16 mm³/s, nawiew 50–100% — WYMAGA dyszy hartowanej!",
        details=(
            "CO ROBI:\n"
            "• Profil pod fosforyzujące PLA Glow: 225°C, 16 mm³/s, flow 0.98, slow_down 5s / 35 mm/s.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Pigment świecący (glinian strontu) jest twardszy niż włókno węglowe — błyskawicznie ściera zwykłą dyszę stalową i zębatki podajnika AMS Lite!\n"
            "• Zalecana dysza hartowana oraz podawanie ze szpuli zewnętrznej przy dużych wydrukach."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="EKSTREMALNIE ŚCIERNY! Niszczy zwykłą dyszę i rurki/podajnik AMS — użyj dyszy hartowanej!",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_petg_translucent",
        name="PETG Translucent (Efekt szkła, 6 mm³/s)",
        category="Filamenty (Tuned)",
        icon="💎",
        short_desc="255→250°C, bardzo wolne 6 mm³/s, flow 1.01, nawiew 10–25% — przejrzystość.",
        details=(
            "CO ROBI:\n"
            "• Maksymalna przezroczystość PETG: powolne 6 mm³/s, wysoka temp. 250°C, minimalny nawiew 10–25%, lekki nadlew flow 1.01.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Drukuje się bardzo wolno! Do prawdziwego efektu szkła ustaw dodatkowo w slicerze: 100% wypełnienia liniowego w jednym kierunku (Aligned Rectilinear) i warstwę 0.10–0.12 mm.\n"
            "• Niski nawiew = słabsze nawisy."
        ),
        badge="🟡 Ostrożnie",
        supports_gcode=False,
        watch_out="Bardzo wolny druk (6 mm³/s); wymaga 100% wypełnienia Aligned Rectilinear dla pełnego efektu szkła.",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_generic_petg",
        name="Generic PETG (Sunlu / eSUN / Spectrum, 12 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🔧",
        short_desc="248→252°C, 12 mm³/s (zamiast 8!), nawiew 25–50% (zamiast 90%), Spiral Lift.",
        details=(
            "CO ROBI:\n"
            "• Naprawia za niski przepływ (8→12 mm³/s) i za mocny nawiew (40–90%→25–50%) w fabrycznym Generic PETG.\n"
            "• Dodaje Spiral Lift + Wipe 1.5 mm i szybsze detale (6s / 25 mm/s).\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Każda marka PETG lubi inną temperaturę (240–255°C) — przy silnym nitkowaniu wysusz szpulę i zrób Temp Tower z zakładki Narzędzia."
        ),
        badge="🟢 Bezpieczny",
        supports_gcode=False,
        watch_out="Przy nowym producencie PETG wysusz szpulę; jeśli nitkuje, obniż temp. o 5°C lub zrób Temp Tower.",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_petg_cf",
        name="PETG-CF Karbon (Sztywne części, 10 mm³/s)",
        category="Filamenty (Tuned)",
        icon="⚙️",
        short_desc="255→258°C, 10 mm³/s, nawiew 15–35%, Spiral Lift — WYMAGA dyszy hartowanej!",
        details=(
            "CO ROBI:\n"
            "• Konstrukcyjny profil PETG-CF: 258°C, 10 mm³/s, flow 0.95, niski nawiew 15–35%, Spiral Lift + Wipe 1.5 mm.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Ścierny — WYMAGA dyszy hartowanej (Hardened Steel)!\n"
            "• Włókno węglowe lubi zatykać dyszę 0.4 mm przy długich wydrukach (bezpieczniejsza dysza 0.6 mm) i musi być idealnie suche."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="Wymaga dyszy hartowanej (najlepiej 0.6 mm) i bardzo suchej szpuli — może przytkać 0.4 mm.",
        sub_group="Inne",
    ),
    Preset(
        id="tuned_tpu_for_ams",
        name="Bambu TPU for AMS (68D, AMS Safe, 12 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🛞",
        short_desc="230°C, 12 mm³/s, twardość 68D — JEDYNE TPU Bambu działające w AMS / AMS Lite! Zero nitkowania.",
        details=(
            "CO ROBI:\n"
            "• Dedykowany profil dla oficjalnego Bambu TPU for AMS (Shore 68D): 230°C, stół 35°C, bezpieczne 12 mm³/s (oficjalne max 18 mm³/s — obniżone pod idealną czystość bez bąbli i nitek), retrakcja 0.6 mm @ 30 mm/s + Wipe 1.5 mm + Spiral Lift.\n"
            "• Idealny na etui do telefonów, odbojniki, klipsy, koła RC i wydruki wielokolorowe z elastycznego materiału.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• Działa w AMS, AMS Lite, AMS 2 Pro i AMS HT — to jedyne sztywniejsze TPU 68D zaprojektowane pod podajnik AMS.\n"
            "• WYMAGANE suszenie przed drukiem (70°C / 8h) i zakaz dyszy 0.2 mm oraz płyty SuperTack (0°C). Użyj kleju na PEI jako separatora."
        ),
        badge="✅ AMS Safe",
        supports_gcode=False,
        watch_out="Działa w AMS / AMS Lite! Twardość 68D (sztywniejsze niż 95A) — wysusz 70°C/8h i daj cienką warstwę kleju na PEI.",
        sub_group="TPU",
    ),
    Preset(
        id="tuned_tpu_95a_hf",
        name="Bambu TPU 95A HF (Szybki elastyczny, 9 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🏃",
        short_desc="230°C, szybkie i stabilne 9 mm³/s (High-Flow), retrakcja 0.4 mm / 25 mm/s — TYLKO szpula zewnętrzna!",
        details=(
            "CO ROBI:\n"
            "• Profil pod Bambu TPU 95A HF (High-Flow): 230°C, stół 35°C, stabilne 9 mm³/s (z 12 mm³/s max) — ok. 2.5× szybszy druk niż zwykłe 95A bez rozciągania filamentu i bez nitek.\n"
            "• Delikatna retrakcja 0.4 mm @ 25 mm/s + Wipe 1.2 mm — świetny na osłony dronów FPV, nóżki antywibracyjne, uszczelki i paski.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• ZAKAZ AMS / AMS Lite — wyłącznie uchwyt zewnętrzny (mały opór szpuli)!\n"
            "• Wysusz przed drukiem (70°C / 8h), nie używaj dyszy 0.2 mm ani SuperTack; na PEI daj cienką warstwę kleju jako separator."
        ),
        badge="Uwaga: Bez AMS",
        supports_gcode=False,
        watch_out="ZAKAZ AMS Lite (tylko szpula zewnętrzna)! Wysusz 70°C/8h — ok. 2.5× szybszy od klasycznego 95A.",
        sub_group="TPU",
    ),
    Preset(
        id="tuned_tpu_95a",
        name="Bambu TPU 95A (Klasyczny / Ultra Bezpieczny, 5 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🧽",
        short_desc="230°C, ultra-bezpieczne 5 mm³/s, retrakcja 0.4 mm / 25 mm/s — TYLKO szpula zewnętrzna!",
        details=(
            "CO ROBI:\n"
            "• Ultra-bezpieczny profil pod klasyczne Bambu TPU 95A oraz zamienniki 95A (eSUN, Overture, Polymaker, Fiberlogy): wolne 5 mm³/s (nie nawija się na zębatki), stół 35°C, delikatna retrakcja 0.4 mm @ 25 mm/s.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• NIGDY nie wkładaj miękkiego TPU 95A do AMS Lite — zaklinuje się w rurkach PTFE i podajniku! Podawaj z uchwytu zewnętrznego.\n"
            "• TPU chłonie wilgoć ekstremalnie szybko (wysusz 70°C / 8h) i bardzo mocno klei się do płyty PEI — użyj cienkiej warstwy kleju jako separatora."
        ),
        badge="Uwaga: Bez AMS",
        supports_gcode=False,
        watch_out="ZAKAZ AMS Lite (tylko uchwyt zewnętrzny)! Najbezpieczniejszy profil pod dowolne 95A — daj klej na PEI.",
        sub_group="TPU",
    ),
    Preset(
        id="tuned_tpu_90a_soft",
        name="Bambu TPU 90A / 85A (Ultra Miękki, 2.2 mm³/s)",
        category="Filamenty (Tuned)",
        icon="🫧",
        short_desc="225°C, ultra-wolne 2.2 mm³/s, mikro-retrakcja 0.2 mm @ 15 mm/s — wyłącznie szpula zewnętrzna bez oporu!",
        details=(
            "CO ROBI:\n"
            "• Oficjalnie zgodny z poradnikiem Bambu Lab Wiki dla serii A1 (TPU 90A / 85A): dysza 225°C, stół 35°C, bardzo wolny przepływ 2.2 mm³/s i minimalna retrakcja 0.2 mm @ 15 mm/s, aby ultra-miękki filament nie owinął się w ekstruderze.\n"
            "• Doskonały na miękkie amortyzatory, opony RC, podeszwy, uszczelki i uchwyty soft-touch.\n\n"
            "⚠️ NA CO UWAŻAĆ:\n"
            "• ZAKAZ AMS Lite! Podawaj z minimalnym oporem (krótki PTFE lub podawanie z góry) i WYŁĄCZ kalibrację Flow Dynamics (K-factor) przy starcie druku!\n"
            "• Dla TPU 85A Bambu Lab zaleca dyszę 0.6 lub 0.8 mm (90A działa też na 0.4 mm). Obowiązkowe suszenie 70°C / 8–12h."
        ),
        badge="🟠 Mniej bezpieczny",
        supports_gcode=False,
        watch_out="ZAKAZ AMS Lite i Flow Dynamics! Tylko 2.2 mm³/s; dla 85A użyj dyszy 0.6/0.8 mm i szpuli na łożyskach.",
        sub_group="TPU",
    ),
]

# Enrich every preset with comprehensive CO ROBI / NA CO UWAŻAĆ documentation
try:
    from .preset_docs import PRESET_RICH_DOCS as _RICH_DOCS
    for _pr in PRESETS:
        if _pr.id in _RICH_DOCS:
            _pr.details, _pr.watch_out = _RICH_DOCS[_pr.id]
except Exception:
    pass

PRESET_BY_ID: Dict[str, Preset] = {p.id: p for p in PRESETS}


# ---------------------------------------------------------------------------
# Single Source of Truth: Filament Preset Overrides & Bambu Studio Profile Specs
# ---------------------------------------------------------------------------

FILAMENT_PRESET_SPECS: Dict[str, Dict[str, Any]] = {
    # --- PLA BASIC ---
    "pla_basic_ultra_safe": {
        "bambu_name": "Bambu PLA Basic @BBL A1M - 1 Bezpieczny (18)",
        "parent_name": "Bambu PLA Basic @BBL A1M",
        "fallback_bid": "GFSA00_02",
        "risk": "safe",
        "log": "[PLA Basic: Ultra Bezpieczny] 215°C, 18 mm³/s, nawiew 60–100%, slow_down 6s/30 mm/s",
        "filament_ov": {
            "nozzle_temperature": ["215"], "nozzle_temperature_initial_layer": ["220"],
            "textured_plate_temp": ["60"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["18"],
            "fan_min_speed": ["60"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["55"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["20%"],
            "slow_down_layer_time": ["6"], "slow_down_min_speed": ["30"],
        },
    },
    "tuned_pla_basic": {
        "bambu_name": "Bambu PLA Basic @BBL A1M - 2 Codzienny Tuned (23)",
        "parent_name": "Bambu PLA Basic @BBL A1M",
        "fallback_bid": "GFSA00_02",
        "risk": "safe",
        "log": "[PLA Basic: Codzienny Tuned] 225°C, bezpieczne 23 mm³/s, nawiew 50–100%, stół 65→62°C",
        "filament_ov": {
            "nozzle_temperature": ["225"], "nozzle_temperature_initial_layer": ["225"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["23"],
            "fan_min_speed": ["50"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["45"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["45"],
        },
    },
    "pla_basic_fast_sport": {
        "bambu_name": "Bambu PLA Basic @BBL A1M - 3 Szybki Mniej Bezp (24)",
        "parent_name": "Bambu PLA Basic @BBL A1M",
        "fallback_bid": "GFSA00_02",
        "risk": "risky",
        "log": "[PLA Basic: Szybki 24 mm³/s] 232°C, 24 mm³/s, nawiew 70–100%, slow_down 3s/60 mm/s (tylko suche PLA Basic/HS!)",
        "filament_ov": {
            "nozzle_temperature": ["232"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["24"],
            "fan_min_speed": ["70"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["35"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["20%"],
            "slow_down_layer_time": ["3"], "slow_down_min_speed": ["60"],
        },
    },
    "pla_basic_turbo_limit": {
        "bambu_name": "Bambu PLA Basic @BBL A1M - 4 Turbo Limit (25)",
        "parent_name": "Bambu PLA Basic @BBL A1M",
        "fallback_bid": "GFSA00_02",
        "risk": "limit",
        "log": "[PLA Basic: Turbo Limit 25 mm³/s] 238°C, 25 mm³/s, nawiew 80–100%, slow_down 2s/80 mm/s (LIMIT DYSZY!)",
        "filament_ov": {
            "nozzle_temperature": ["238"], "nozzle_temperature_initial_layer": ["235"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["25"],
            "fan_min_speed": ["80"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["30"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["20%"],
            "slow_down_layer_time": ["2"], "slow_down_min_speed": ["80"],
        },
    },

    # --- PLA MATTE ---
    "pla_matte_safe_matte": {
        "bambu_name": "Bambu PLA Matte @BBL A1M - 1 Bezpieczny Mat (16)",
        "parent_name": "Bambu PLA Matte @BBL A1M",
        "fallback_bid": "GFSA01_02",
        "risk": "safe",
        "log": "[PLA Matte: Bezpieczny Mat] 215°C, 16 mm³/s, flow 0.97, nawiew 55–100% (głęboki mat)",
        "filament_ov": {
            "nozzle_temperature": ["215"], "nozzle_temperature_initial_layer": ["220"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.97"], "filament_max_volumetric_speed": ["16"],
            "fan_min_speed": ["55"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["50"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["6"], "slow_down_min_speed": ["30"],
        },
    },
    "tuned_pla_matte": {
        "bambu_name": "Bambu PLA Matte @BBL A1M - 2 Codzienny Tuned (22)",
        "parent_name": "Bambu PLA Matte @BBL A1M",
        "fallback_bid": "GFSA01_02",
        "risk": "safe",
        "log": "[PLA Matte: Codzienny Tuned] 225°C, flow 0.97, bezpieczne 22 mm³/s, nawiew 45–90%",
        "filament_ov": {
            "nozzle_temperature": ["225"], "nozzle_temperature_initial_layer": ["225"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.97"], "filament_max_volumetric_speed": ["22"],
            "fan_min_speed": ["45"], "fan_max_speed": ["90"], "fan_cooling_layer_time": ["40"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["40"],
        },
    },
    "pla_matte_strong_z": {
        "bambu_name": "Bambu PLA Matte @BBL A1M - 3 Mocne Warstwy Z (20)",
        "parent_name": "Bambu PLA Matte @BBL A1M",
        "fallback_bid": "GFSA01_02",
        "risk": "caution",
        "log": "[PLA Matte: Mocne Warstwy Z] 232°C, 20 mm³/s, flow 0.98, nawiew 30–65% (lekka satyna)",
        "filament_ov": {
            "nozzle_temperature": ["232"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["20"],
            "fan_min_speed": ["30"], "fan_max_speed": ["65"], "fan_cooling_layer_time": ["35"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["5"], "slow_down_min_speed": ["35"],
        },
    },
    "pla_matte_fast_risk": {
        "bambu_name": "Bambu PLA Matte @BBL A1M - 4 Szybki Mniej Bezp (23)",
        "parent_name": "Bambu PLA Matte @BBL A1M",
        "fallback_bid": "GFSA01_02",
        "risk": "risky",
        "log": "[PLA Matte: Szybki 23 mm³/s] 235°C, 23 mm³/s, flow 0.97, nawiew 65–100% (uwaga na wypełniacze!)",
        "filament_ov": {
            "nozzle_temperature": ["235"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.97"], "filament_max_volumetric_speed": ["23"],
            "fan_min_speed": ["65"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["35"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["20%"],
            "slow_down_layer_time": ["3"], "slow_down_min_speed": ["55"],
        },
    },

    # --- PETG BASIC ---
    "petg_basic_ultra_safe": {
        "bambu_name": "Bambu PETG Basic @BBL A1M - 1 Bezpieczny Zero Nitek (11)",
        "parent_name": "Bambu PETG Basic @BBL A1M 0.4 nozzle",
        "fallback_bid": "GFSG00_03",
        "risk": "safe",
        "log": "[PETG Basic: Ultra Bezpieczny] 245→248°C, stół 72→70°C, 11 mm³/s, retrakcja 0.7 + Wipe 1.8 + Spiral Lift",
        "filament_ov": {
            "nozzle_temperature": ["248"], "nozzle_temperature_initial_layer": ["245"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.94"], "filament_max_volumetric_speed": ["11"],
            "fan_min_speed": ["20"], "fan_max_speed": ["45"], "fan_cooling_layer_time": ["25"],
            "overhang_fan_speed": ["75"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["8"], "slow_down_min_speed": ["20"],
            "filament_retraction_length": ["0.7"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.8"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "tuned_petg_basic": {
        "bambu_name": "Bambu PETG Basic @BBL A1M - 2 Codzienny Tuned (14)",
        "parent_name": "Bambu PETG Basic @BBL A1M 0.4 nozzle",
        "fallback_bid": "GFSG00_03",
        "risk": "safe",
        "log": "[PETG Basic: Codzienny Tuned] 245→250°C, stół 72→70°C, 14 mm³/s, nawisy 80%, Spiral Lift + Wipe 1.5 mm",
        "filament_ov": {
            "nozzle_temperature": ["250"], "nozzle_temperature_initial_layer": ["245"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.94"], "filament_max_volumetric_speed": ["14"],
            "fan_min_speed": ["25"], "fan_max_speed": ["50"], "fan_cooling_layer_time": ["25"],
            "overhang_fan_speed": ["80"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["6"], "slow_down_min_speed": ["25"],
            "filament_retraction_length": ["0.6"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "petg_basic_strong": {
        "bambu_name": "Bambu PETG Basic @BBL A1M - 3 Pancerny Wytrzymaly (12)",
        "parent_name": "Bambu PETG Basic @BBL A1M 0.4 nozzle",
        "fallback_bid": "GFSG00_03",
        "risk": "caution",
        "log": "[PETG Basic: Pancerny] 252→258°C, 12 mm³/s, flow 0.96, nawiew 10–25%, bezpieczny stół 74→72°C (A1 mini max 80°C)",
        "filament_ov": {
            "nozzle_temperature": ["258"], "nozzle_temperature_initial_layer": ["252"],
            "textured_plate_temp": ["72"], "textured_plate_temp_initial_layer": ["74"],
            "filament_flow_ratio": ["0.96"], "filament_max_volumetric_speed": ["12"],
            "fan_min_speed": ["10"], "fan_max_speed": ["25"], "fan_cooling_layer_time": ["20"],
            "overhang_fan_speed": ["60"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["4"],
            "slow_down_layer_time": ["7"], "slow_down_min_speed": ["20"],
            "filament_retraction_length": ["0.6"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "petg_basic_fast_risk": {
        "bambu_name": "Bambu PETG Basic @BBL A1M - 4 Szybki Mniej Bezp (16.5)",
        "parent_name": "Bambu PETG Basic @BBL A1M 0.4 nozzle",
        "fallback_bid": "GFSG00_03",
        "risk": "risky",
        "log": "[PETG Basic: Szybki 16.5 mm³/s] 252→260°C, stół 72→70°C, 16.5 mm³/s, nawiew 35–65%",
        "filament_ov": {
            "nozzle_temperature": ["260"], "nozzle_temperature_initial_layer": ["252"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.94"], "filament_max_volumetric_speed": ["16.5"],
            "fan_min_speed": ["35"], "fan_max_speed": ["65"], "fan_cooling_layer_time": ["20"],
            "overhang_fan_speed": ["90"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["35"],
            "filament_retraction_length": ["0.6"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },

    # --- PETG HF ---
    "tuned_petg_hf": {
        "bambu_name": "Bambu PETG HF @BBL A1M - 1 Codzienny Tuned (19.5)",
        "parent_name": "Bambu PETG HF @BBL A1M",
        "fallback_bid": "GFSG02_06",
        "risk": "safe",
        "log": "[PETG HF: Codzienny Tuned] 240→248°C, stół 72→70°C, 19.5 mm³/s, 3 warstwy bez nawiewu, Spiral Lift + Wipe 1.5 mm",
        "filament_ov": {
            "nozzle_temperature": ["248"], "nozzle_temperature_initial_layer": ["240"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.94"], "filament_max_volumetric_speed": ["19.5"],
            "fan_min_speed": ["25"], "fan_max_speed": ["50"], "fan_cooling_layer_time": ["20"],
            "overhang_fan_speed": ["90"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["5"], "slow_down_min_speed": ["30"],
            "filament_retraction_length": ["0.6"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "petg_hf_fast_risk": {
        "bambu_name": "Bambu PETG HF @BBL A1M - 2 Szybki Mniej Bezp (21)",
        "parent_name": "Bambu PETG HF @BBL A1M",
        "fallback_bid": "GFSG02_06",
        "risk": "risky",
        "log": "[PETG HF: Szybki 21 mm³/s] 245→258°C, stół 72→70°C, 21 mm³/s, nawiew 35–65%",
        "filament_ov": {
            "nozzle_temperature": ["258"], "nozzle_temperature_initial_layer": ["245"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.94"], "filament_max_volumetric_speed": ["21"],
            "fan_min_speed": ["35"], "fan_max_speed": ["65"], "fan_cooling_layer_time": ["20"],
            "overhang_fan_speed": ["95"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["40"],
            "filament_retraction_length": ["0.6"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },

    # --- INNE FILAMENTY ---
    "tuned_pla_silk": {
        "bambu_name": "Bambu PLA Silk @BBL A1M - Tuned (12)",
        "parent_name": "Bambu PLA Silk @BBL A1M",
        "fallback_bid": "GFSA05_02",
        "risk": "safe",
        "log": "[PLA Silk Tuned] 230°C, 12 mm³/s, ściany zewn. 55 mm/s (lustrzany połysk)",
        "process_ov": {
            "outer_wall_speed": "55",
            "top_surface_speed": "75",
            "outer_wall_acceleration": "3000",
        },
        "filament_ov": {
            "nozzle_temperature": ["230"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["12"],
            "fan_min_speed": ["60"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "overhang_fan_threshold": ["25%"], "slow_down_layer_time": ["5"], "slow_down_min_speed": ["30"],
        },
    },
    "tuned_generic_pla_hs": {
        "bambu_name": "Generic PLA HS @BBL A1M - Tuned (18)",
        "parent_name": "Generic PLA @BBL A1M",
        "fallback_bid": "GFSL99_02",
        "risk": "safe",
        "log": "[Generic PLA HS] 220°C, bezpieczne 18 mm³/s, nawiew 50–100%, slow_down 4s/40 mm/s",
        "filament_ov": {
            "nozzle_temperature": ["220"], "nozzle_temperature_initial_layer": ["220"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["18"],
            "fan_min_speed": ["50"], "fan_max_speed": ["100"], "fan_cooling_layer_time": ["45"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["40"],
        },
    },
    "tuned_pla_tough": {
        "bambu_name": "Bambu PLA Tough @BBL A1M - Tuned (21)",
        "parent_name": "Bambu PLA Tough @BBL A1M",
        "fallback_bid": "GFSA03_02",
        "risk": "safe",
        "log": "[PLA Tough / PLA+] 225°C, 21 mm³/s, nawiew 40–80% (mocne warstwy Z)",
        "filament_ov": {
            "nozzle_temperature": ["225"], "nozzle_temperature_initial_layer": ["225"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["21"],
            "fan_min_speed": ["40"], "fan_max_speed": ["80"], "fan_cooling_layer_time": ["35"],
            "overhang_fan_speed": ["100"], "overhang_fan_threshold": ["25%"],
            "slow_down_layer_time": ["4"], "slow_down_min_speed": ["40"],
        },
    },
    "tuned_pla_wood_marble": {
        "bambu_name": "Bambu PLA Wood @BBL A1M - Tuned (14)",
        "parent_name": "Bambu PLA Wood @BBL A1M",
        "fallback_bid": "GFSA16_02",
        "risk": "caution",
        "log": "[PLA Wood/Marble] 220°C, bezpieczne 14 mm³/s, krótka retrakcja 0.5 mm (anty-zator, dysza ≥0.4 mm)",
        "filament_ov": {
            "nozzle_temperature": ["220"], "nozzle_temperature_initial_layer": ["220"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["14"],
            "fan_min_speed": ["50"], "fan_max_speed": ["90"], "overhang_fan_speed": ["100"],
            "overhang_fan_threshold": ["25%"], "slow_down_layer_time": ["5"], "slow_down_min_speed": ["35"],
            "filament_retraction_length": ["0.5"], "filament_wipe": ["1"], "filament_wipe_distance": ["1"],
        },
    },
    "tuned_pla_cf": {
        "bambu_name": "Bambu PLA-CF @BBL A1M - Tuned (15, Hartowana)",
        "parent_name": "Bambu PLA-CF @BBL A1M",
        "fallback_bid": "GFSA50_02",
        "risk": "risky",
        "log": "[PLA-CF Karbon] 230°C, 15 mm³/s, flow 0.97, nawiew 50–80% (dysza hartowana!)",
        "filament_ov": {
            "nozzle_temperature": ["230"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.97"], "filament_max_volumetric_speed": ["15"],
            "fan_min_speed": ["50"], "fan_max_speed": ["80"], "overhang_fan_speed": ["100"],
            "overhang_fan_threshold": ["25%"], "slow_down_layer_time": ["5"], "slow_down_min_speed": ["35"],
        },
    },
    "tuned_pla_glow": {
        "bambu_name": "Bambu PLA Glow @BBL A1M - Tuned (16, Hartowana)",
        "parent_name": "Bambu PLA Glow @BBL A1M",
        "fallback_bid": "GFSA12_02",
        "risk": "risky",
        "log": "[PLA Glow] 225°C, 16 mm³/s, nawiew 50–100% (dysza hartowana!)",
        "filament_ov": {
            "nozzle_temperature": ["225"], "nozzle_temperature_initial_layer": ["225"],
            "textured_plate_temp": ["62"], "textured_plate_temp_initial_layer": ["65"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["16"],
            "fan_min_speed": ["50"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "overhang_fan_threshold": ["25%"], "slow_down_layer_time": ["5"], "slow_down_min_speed": ["35"],
        },
    },
    "tuned_petg_translucent": {
        "bambu_name": "Bambu PETG Translucent @BBL A1M - Efekt Szkla (6)",
        "parent_name": "Bambu PETG Translucent @BBL A1M",
        "fallback_bid": "GFSG01_02",
        "risk": "caution",
        "log": "[PETG Translucent] 255→250°C, stół 72→70°C, 6 mm³/s, flow 1.01, nawiew 10–25%, Wipe 1.2 mm",
        "filament_ov": {
            "nozzle_temperature": ["250"], "nozzle_temperature_initial_layer": ["255"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["1.01"], "filament_max_volumetric_speed": ["6"],
            "fan_min_speed": ["10"], "fan_max_speed": ["25"], "overhang_fan_speed": ["60"],
            "overhang_fan_threshold": ["25%"], "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["6"], "slow_down_min_speed": ["15"],
            "filament_retraction_length": ["0.4"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.2"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "tuned_generic_petg": {
        "bambu_name": "Generic PETG @BBL A1M - Tuned (12)",
        "parent_name": "Generic PETG @BBL A1M",
        "fallback_bid": "GFSG99_02",
        "risk": "safe",
        "log": "[Generic PETG] 248→252°C, stół 72→70°C, bezpieczne 12 mm³/s, nawiew 25–50%, Spiral Lift",
        "filament_ov": {
            "nozzle_temperature": ["252"], "nozzle_temperature_initial_layer": ["248"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.95"], "filament_max_volumetric_speed": ["12"],
            "fan_min_speed": ["25"], "fan_max_speed": ["50"], "fan_cooling_layer_time": ["25"],
            "overhang_fan_speed": ["80"], "overhang_fan_threshold": ["25%"],
            "close_fan_the_first_x_layers": ["3"], "slow_down_layer_time": ["6"],
            "slow_down_min_speed": ["25"], "filament_retraction_length": ["0.6"],
            "filament_wipe": ["1"], "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "tuned_petg_cf": {
        "bambu_name": "Bambu PETG-CF @BBL A1M - Tuned (10, Hartowana)",
        "parent_name": "Bambu PETG-CF @BBL A1M",
        "fallback_bid": "GFSG50_02",
        "risk": "risky",
        "log": "[PETG-CF Karbon] 255→258°C, stół 72→70°C, 10 mm³/s, nawiew 15–35%, Spiral Lift (dysza hartowana!)",
        "filament_ov": {
            "nozzle_temperature": ["258"], "nozzle_temperature_initial_layer": ["255"],
            "textured_plate_temp": ["70"], "textured_plate_temp_initial_layer": ["72"],
            "filament_flow_ratio": ["0.95"], "filament_max_volumetric_speed": ["10"],
            "fan_min_speed": ["15"], "fan_max_speed": ["35"], "overhang_fan_speed": ["70"],
            "overhang_fan_threshold": ["25%"], "close_fan_the_first_x_layers": ["3"],
            "slow_down_layer_time": ["5"], "slow_down_min_speed": ["25"],
            "filament_retraction_length": ["0.5"], "filament_wipe": ["1"],
            "filament_wipe_distance": ["1.5"], "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "tuned_tpu_for_ams": {
        "bambu_name": "Bambu TPU for AMS @BBL A1M - Tuned (12, AMS Safe)",
        "parent_name": "Bambu TPU for AMS @BBL A1M",
        "fallback_parent_name": "Bambu TPU 95A @BBL A1M",
        "fallback_bid": "GFSU02_00",
        "risk": "safe",
        "log": "[Bambu TPU for AMS 68D] 230°C, 12 mm³/s, stół 35°C, retrakcja 0.6 mm @ 30 mm/s + Wipe 1.5 mm (AMS Safe!)",
        "filament_ov": {
            "nozzle_temperature": ["230"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["35"], "textured_plate_temp_initial_layer": ["35"],
            "filament_flow_ratio": ["1.0"], "filament_max_volumetric_speed": ["12"],
            "fan_min_speed": ["70"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "close_fan_the_first_x_layers": ["1"], "slow_down_layer_time": ["6"],
            "slow_down_min_speed": ["25"], "filament_retraction_length": ["0.6"],
            "filament_retraction_speed": ["30"], "filament_deretraction_speed": ["30"],
            "filament_wipe": ["1"], "filament_wipe_distance": ["1.5"],
            "filament_z_hop_types": ["Spiral Lift"],
        },
    },
    "tuned_tpu_95a_hf": {
        "bambu_name": "Bambu TPU 95A HF @BBL A1M - Tuned (9, Bez AMS)",
        "parent_name": "Bambu TPU 95A HF @BBL A1M",
        "fallback_parent_name": "Bambu TPU 95A @BBL A1M",
        "fallback_bid": "GFSU00_02",
        "risk": "safe",
        "log": "[Bambu TPU 95A HF] 230°C, szybkie 9 mm³/s, stół 35°C, retrakcja 0.4 mm @ 25 mm/s + Wipe (BEZ AMS!)",
        "filament_ov": {
            "nozzle_temperature": ["230"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["35"], "textured_plate_temp_initial_layer": ["35"],
            "filament_flow_ratio": ["1.0"], "filament_max_volumetric_speed": ["9"],
            "fan_min_speed": ["80"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "close_fan_the_first_x_layers": ["1"], "slow_down_layer_time": ["6"],
            "slow_down_min_speed": ["20"], "filament_retraction_length": ["0.4"],
            "filament_retraction_speed": ["25"], "filament_deretraction_speed": ["25"],
            "filament_wipe": ["1"], "filament_wipe_distance": ["1.2"],
        },
    },
    "tuned_tpu_95a": {
        "bambu_name": "Bambu TPU 95A @BBL A1M - Tuned (5, Bez AMS)",
        "parent_name": "Bambu TPU 95A @BBL A1M",
        "fallback_bid": "GFSU01_02",
        "risk": "limit",
        "log": "[TPU 95A] 230°C, bezpieczne 5 mm³/s, stół 35°C, retrakcja 0.4 mm @ 25 mm/s (BEZ AMS!)",
        "filament_ov": {
            "nozzle_temperature": ["230"], "nozzle_temperature_initial_layer": ["230"],
            "textured_plate_temp": ["35"], "textured_plate_temp_initial_layer": ["35"],
            "filament_flow_ratio": ["1.0"], "filament_max_volumetric_speed": ["5"],
            "fan_min_speed": ["80"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "close_fan_the_first_x_layers": ["1"], "slow_down_layer_time": ["6"],
            "slow_down_min_speed": ["20"], "filament_retraction_length": ["0.4"],
            "filament_retraction_speed": ["25"], "filament_deretraction_speed": ["25"],
            "filament_wipe": ["1"], "filament_wipe_distance": ["1"],
        },
    },
    "tuned_tpu_90a_soft": {
        "bambu_name": "Bambu TPU 90A @BBL A1M - Ultra Miekki (2.2, Bez AMS)",
        "parent_name": "Bambu TPU 90A @BBL A1M",
        "fallback_parent_name": "Bambu TPU 95A @BBL A1M",
        "fallback_bid": "GFSU03_00",
        "risk": "limit",
        "log": "[Bambu TPU 90A/85A] 225°C, ultra-wolne 2.2 mm³/s, stół 35°C, mikro-retrakcja 0.2 mm @ 15 mm/s (BEZ AMS!)",
        "filament_ov": {
            "nozzle_temperature": ["225"], "nozzle_temperature_initial_layer": ["225"],
            "textured_plate_temp": ["35"], "textured_plate_temp_initial_layer": ["35"],
            "filament_flow_ratio": ["1.0"], "filament_max_volumetric_speed": ["2.2"],
            "fan_min_speed": ["80"], "fan_max_speed": ["100"], "overhang_fan_speed": ["100"],
            "close_fan_the_first_x_layers": ["1"], "slow_down_layer_time": ["8"],
            "slow_down_min_speed": ["15"], "filament_retraction_length": ["0.2"],
            "filament_retraction_speed": ["15"], "filament_deretraction_speed": ["15"],
            "filament_wipe": ["1"], "filament_wipe_distance": ["0.8"],
        },
    },
}


# ---------------------------------------------------------------------------
# Single Source of Truth: 30 Verified Custom Print (Process) Profiles by Height
# ---------------------------------------------------------------------------

PROCESS_PRESET_SPECS: Dict[str, Dict[str, Any]] = {
    # ================= 0.08 mm (3 TIERS: 1-3) =================
    "proc_008_1_miniatures": {
        "height": "0.08 mm",
        "bambu_name": "0.08mm [1/3] Resin-Like Miniatures (Scarf) @BBL A1M",
        "parent_name": "0.08mm High Quality @BBL A1M",
        "fallback_bid": "GP101",
        "desc": "Ekstremalny detal jak z żywicy na dyszy 0.4 mm: 0.08 mm, 3 ściany, Gyroid 12%, 55 mm/s, Scarf Joint z tyłu, gotowe podpory Tree Strong Anti-Knock (2 ściany).",
        "watch_out": "Bardzo długi czas druku — wyłącznie do małych figurek, popiersi i miniatur (najlepiej PLA Matte [1/4] lub PLA Basic [1/4]).",
        "process_ov": {
            "layer_height": "0.08", "initial_layer_print_height": "0.16",
            "wall_loops": "3", "top_shell_layers": "9", "top_shell_thickness": "0.72", "bottom_shell_layers": "5",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.08",
            "seam_slope_type": "contour", "seam_position": "back",
            "outer_wall_speed": ["55"], "inner_wall_speed": ["120"], "sparse_infill_speed": ["160"],
            "top_surface_speed": ["90"], "initial_layer_speed": ["35"],
            "default_acceleration": ["3000"], "outer_wall_acceleration": ["1800"],
            "travel_short_distance_acceleration": ["3500"],
            "support_type": "tree(auto)", "support_style": "tree_slim",
            "tree_support_wall_count": "2", "tree_support_brim_width": "6",
            "reduce_crossing_wall": "1", "support_speed": ["75"],
            "support_top_z_distance": "0.16", "support_on_build_plate_only": "1",
        },
    },
    "proc_008_2_display": {
        "height": "0.08 mm",
        "bambu_name": "0.08mm [2/3] Fine Display & Lithophanes @BBL A1M",
        "parent_name": "0.08mm Extra Fine @BBL A1M",
        "fallback_bid": "GP049",
        "desc": "Gładkie modele wystawowe, biżuteria i litofany: 3 ściany, Gyroid 15%, Arachne, 90 mm/s, monotonicline.",
        "watch_out": "Zauważalnie szybszy niż [1/3], nadal z niemal niewidocznymi warstwami na łagodnych zaokrągleniach.",
        "process_ov": {
            "layer_height": "0.08", "initial_layer_print_height": "0.16",
            "wall_loops": "3", "top_shell_layers": "9", "top_shell_thickness": "0.72", "bottom_shell_layers": "5",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["90"], "inner_wall_speed": ["170"], "sparse_infill_speed": ["210"],
            "top_surface_speed": ["120"], "initial_layer_speed": ["40"],
            "default_acceleration": ["4500"], "outer_wall_acceleration": ["2800"],
            "travel_short_distance_acceleration": ["5000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_008_3_fast": {
        "height": "0.08 mm",
        "bambu_name": "0.08mm [3/3] Fast Extra Fine (Crosshatch) @BBL A1M",
        "parent_name": "0.08mm Extra Fine @BBL A1M",
        "fallback_bid": "GP049",
        "desc": "Najszybsze 0.08 mm: 2 ściany, bezkolizyjne Crosshatch 12%, 130 mm/s, przysp. 5000 mm/s².",
        "watch_out": "Najlepiej sprawdza się na suchym PLA Basic / Matte; do PLA Silk wybierz [1/3] lub 0.12mm [2/5].",
        "process_ov": {
            "layer_height": "0.08", "initial_layer_print_height": "0.16",
            "wall_loops": "2", "top_shell_layers": "9", "top_shell_thickness": "0.72", "bottom_shell_layers": "4",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "crosshatch",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["130"], "inner_wall_speed": ["220"], "sparse_infill_speed": ["250"],
            "top_surface_speed": ["140"], "initial_layer_speed": ["45"],
            "default_acceleration": ["5000"], "outer_wall_acceleration": ["3500"],
            "travel_short_distance_acceleration": ["5500"],
        },
    },

    # ================= 0.12 mm (5 TIERS: 1-5) =================
    "proc_012_1_figurines": {
        "height": "0.12 mm",
        "bambu_name": "0.12mm [1/5] Ultra Detail Figurines (Scarf) @BBL A1M",
        "parent_name": "0.12mm High Quality @BBL A1M",
        "fallback_bid": "GP105",
        "desc": "Miniatury i figurki: 0.12 mm, 3 ściany, 6 górnych warstw, wolne 65 mm/s, Scarf Joint z tyłu, gotowe podpory Tree Strong Anti-Knock (2 ściany).",
        "watch_out": "Długi czas druku, ale rewelacyjna jakość detalu — łącz z PLA Matte [1/4] lub PLA Basic [1/4].",
        "process_ov": {
            "layer_height": "0.12", "initial_layer_print_height": "0.16",
            "wall_loops": "3", "top_shell_layers": "6", "top_shell_thickness": "0.72", "bottom_shell_layers": "4",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.08",
            "seam_slope_type": "contour", "seam_position": "back",
            "outer_wall_speed": ["65"], "inner_wall_speed": ["140"], "sparse_infill_speed": ["180"],
            "top_surface_speed": ["100"], "initial_layer_speed": ["35"],
            "default_acceleration": ["3500"], "outer_wall_acceleration": ["2000"],
            "travel_short_distance_acceleration": ["4000"],
            "support_type": "tree(auto)", "support_style": "tree_slim",
            "tree_support_wall_count": "2", "tree_support_brim_width": "6",
            "reduce_crossing_wall": "1", "support_speed": ["80"],
            "support_top_z_distance": "0.2", "support_on_build_plate_only": "1",
        },
    },
    "proc_012_2_silk_mirror": {
        "height": "0.12 mm",
        "bambu_name": "0.12mm [2/5] Silk & Glossy Mirror Finish @BBL A1M",
        "parent_name": "0.12mm High Quality @BBL A1M",
        "fallback_bid": "GP105",
        "desc": "Lustrzany, równy połysk pod PLA Silk / Silk+: stałe 50 mm/s na ścianie zewn., przysp. 1800, Scarf Joint, Gyroid 15%.",
        "watch_out": "Nie włączaj trybu Sport (124%) w trakcie druku — stała niska prędkość to sekret lustrzanego połysku!",
        "process_ov": {
            "layer_height": "0.12", "initial_layer_print_height": "0.16",
            "wall_loops": "3", "top_shell_layers": "6", "top_shell_thickness": "0.72", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "seam_slope_type": "contour", "seam_position": "aligned",
            "outer_wall_speed": ["50"], "inner_wall_speed": ["130"], "sparse_infill_speed": ["170"],
            "top_surface_speed": ["75"], "initial_layer_speed": ["35"],
            "default_acceleration": ["3000"], "outer_wall_acceleration": ["1800"],
            "travel_short_distance_acceleration": ["4000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_012_3_balanced": {
        "height": "0.12 mm",
        "bambu_name": "0.12mm [3/5] Daily Fine Balanced @BBL A1M",
        "parent_name": "0.12mm Fine @BBL A1M",
        "fallback_bid": "GP044",
        "desc": "Złoty środek dla 0.12 mm: 3 ściany, Gyroid 15%, Arachne, 110 mm/s — o ~30% szybszy od Ultra Detail.",
        "watch_out": "Świetny na ozdoby, małe obudowy, breloki i modele z drobnymi napisami.",
        "process_ov": {
            "layer_height": "0.12", "initial_layer_print_height": "0.16",
            "wall_loops": "3", "top_shell_layers": "6", "top_shell_thickness": "0.72", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["110"], "inner_wall_speed": ["200"], "sparse_infill_speed": ["230"],
            "top_surface_speed": ["130"], "initial_layer_speed": ["40"],
            "default_acceleration": ["5000"], "outer_wall_acceleration": ["3000"],
            "travel_short_distance_acceleration": ["5500"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_012_4_gears": {
        "height": "0.12 mm",
        "bambu_name": "0.12mm [4/5] Precision Gears & Threads @BBL A1M",
        "parent_name": "0.12mm Fine @BBL A1M",
        "fallback_bid": "GP044",
        "desc": "Pod małe zębatki, gwinty i ciasne pasowania: 4 ściany, Gyroid 25%, kompensacja otworów +0.05 mm, 95 mm/s.",
        "watch_out": "Kompensacja xy_hole_compensation = +0.05 mm sprawia, że śruby i łożyska wchodzą bez rozwiercania!",
        "process_ov": {
            "layer_height": "0.12", "initial_layer_print_height": "0.16",
            "wall_loops": "4", "top_shell_layers": "7", "top_shell_thickness": "0.84", "bottom_shell_layers": "5",
            "sparse_infill_density": "25%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "xy_hole_compensation": "0.05",
            "outer_wall_speed": ["95"], "inner_wall_speed": ["160"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["110"], "bridge_speed": ["40"], "initial_layer_speed": ["35"],
            "default_acceleration": ["4200"], "outer_wall_acceleration": ["2800"],
            "travel_short_distance_acceleration": ["4500"], "infill_wall_overlap": "25%",
        },
    },
    "proc_012_5_fast": {
        "height": "0.12 mm",
        "bambu_name": "0.12mm [5/5] Fast Fine (Crosshatch) @BBL A1M",
        "parent_name": "0.12mm Fine @BBL A1M",
        "fallback_bid": "GP044",
        "desc": "Najszybsze 0.12 mm: 2 ściany, bezkolizyjne Crosshatch 12%, 150 mm/s, przysp. 6000 mm/s².",
        "watch_out": "Dla bardzo błyszczącego PLA Silk lepiej wybrać [2/5].",
        "process_ov": {
            "layer_height": "0.12", "initial_layer_print_height": "0.18",
            "wall_loops": "2", "top_shell_layers": "6", "top_shell_thickness": "0.72", "bottom_shell_layers": "4",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "crosshatch",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["150"], "inner_wall_speed": ["250"], "sparse_infill_speed": ["270"],
            "top_surface_speed": ["160"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6000"], "outer_wall_acceleration": ["4000"],
            "travel_short_distance_acceleration": ["6500"],
        },
    },

    # ================= 0.16 mm (5 TIERS: 1-5) =================
    "proc_016_1_display": {
        "height": "0.16 mm",
        "bambu_name": "0.16mm [1/5] Showroom Display (Scarf) @BBL A1M",
        "parent_name": "0.16mm High Quality @BBL A1M",
        "fallback_bid": "GP109",
        "desc": "0.16 mm na półkę i prezenty: 3 ściany, Gyroid 15%, ukryty szew Scarf Joint, wolne 85 mm/s bez ghostingu.",
        "watch_out": "Bardzo gładka powierzchnia i równy połysk kosztem ~35% dłuższego czasu niż 0.20 mm.",
        "process_ov": {
            "layer_height": "0.16", "initial_layer_print_height": "0.2",
            "wall_loops": "3", "top_shell_layers": "5", "top_shell_thickness": "0.8", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "seam_slope_type": "contour", "seam_position": "aligned",
            "outer_wall_speed": ["85"], "inner_wall_speed": ["175"], "sparse_infill_speed": ["210"],
            "top_surface_speed": ["115"], "initial_layer_speed": ["40"],
            "default_acceleration": ["4000"], "outer_wall_acceleration": ["2500"],
            "travel_short_distance_acceleration": ["5000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_016_2_silk_matte": {
        "height": "0.16 mm",
        "bambu_name": "0.16mm [2/5] Silk & Matte Smooth Walls @BBL A1M",
        "parent_name": "0.16mm High Quality @BBL A1M",
        "fallback_bid": "GP109",
        "desc": "Stała, spokojna prędkość 60 mm/s na ścianie zewnętrznej (zero pasów połysku na PLA Matte i PLA Silk!), 3 ściany, Gyroid 15%.",
        "watch_out": "Eliminuje poziome 'pasy połysku' przy zmianach geometrii — idealny na wazony i dekoracje.",
        "process_ov": {
            "layer_height": "0.16", "initial_layer_print_height": "0.2",
            "wall_loops": "3", "top_shell_layers": "5", "top_shell_thickness": "0.8", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "seam_slope_type": "contour", "seam_position": "aligned",
            "outer_wall_speed": ["60"], "inner_wall_speed": ["150"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["90"], "initial_layer_speed": ["40"],
            "default_acceleration": ["3500"], "outer_wall_acceleration": ["2200"],
            "travel_short_distance_acceleration": ["4500"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_016_3_optimal": {
        "height": "0.16 mm",
        "bambu_name": "0.16mm [3/5] Daily Optimal Balanced @BBL A1M",
        "parent_name": "0.16mm Optimal @BBL A1M",
        "fallback_bid": "GP045",
        "desc": "Ulubiony profil między 0.12 a 0.20 mm: drobne warstwy, 2 ściany, Gyroid 15%, Arachne, 140 mm/s.",
        "watch_out": "Złoty środek gdy chcesz wyraźnie gładszy model niż 0.20 mm bez czekania wieków.",
        "process_ov": {
            "layer_height": "0.16", "initial_layer_print_height": "0.2",
            "wall_loops": "2", "top_shell_layers": "5", "top_shell_thickness": "0.8", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["140"], "inner_wall_speed": ["240"], "sparse_infill_speed": ["260"],
            "top_surface_speed": ["140"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6000"], "outer_wall_acceleration": ["3800"],
            "travel_short_distance_acceleration": ["6000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_016_4_strong": {
        "height": "0.16 mm",
        "bambu_name": "0.16mm [4/5] Heavy Duty Precision (4 Walls) @BBL A1M",
        "parent_name": "0.16mm Optimal @BBL A1M",
        "fallback_bid": "GP045",
        "desc": "Pod gwinty, zębatki i precyzyjne mechanizmy: 0.16 mm, 4 ściany, Gyroid 25%, spokojne 110 mm/s.",
        "watch_out": "Świetna dokładność gwintów i bardzo mocny zgrzew międzywarstwowy (PLA+ i PETG).",
        "process_ov": {
            "layer_height": "0.16", "initial_layer_print_height": "0.2",
            "wall_loops": "4", "top_shell_layers": "6", "top_shell_thickness": "0.96", "bottom_shell_layers": "5",
            "sparse_infill_density": "25%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "outer_wall_speed": ["110"], "inner_wall_speed": ["170"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["120"], "bridge_speed": ["40"], "initial_layer_speed": ["40"],
            "default_acceleration": ["4800"], "outer_wall_acceleration": ["3200"],
            "travel_short_distance_acceleration": ["5000"], "infill_wall_overlap": "25%",
        },
    },
    "proc_016_5_fast": {
        "height": "0.16 mm",
        "bambu_name": "0.16mm [5/5] Fast Optimal (Crosshatch) @BBL A1M",
        "parent_name": "0.16mm Optimal @BBL A1M",
        "fallback_bid": "GP045",
        "desc": "Szybkie 0.16 mm: 2 ściany, Crosshatch 12%, 185 mm/s, przysp. 7500 mm/s² — gładkie jak 0.16, szybkie jak 0.20!",
        "watch_out": "Na bardzo małych detalach i PETG lepiej użyć poziomu [3/5].",
        "process_ov": {
            "layer_height": "0.16", "initial_layer_print_height": "0.2",
            "wall_loops": "2", "top_shell_layers": "5", "top_shell_thickness": "0.8", "bottom_shell_layers": "3",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "crosshatch",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["185"], "inner_wall_speed": ["280"], "sparse_infill_speed": ["290"],
            "top_surface_speed": ["170"], "initial_layer_speed": ["55"],
            "default_acceleration": ["7500"], "outer_wall_acceleration": ["5000"],
            "travel_short_distance_acceleration": ["7500"], "infill_wall_overlap": "20%",
        },
    },

    # ================= 0.20 mm (7 TIERS: 1-7 — MAIN WORKHORSE!) =================
    "proc_020_1_ultra_quiet": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [1/7] Ultra Quality & Silent Night @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Najładniejsze i najcichsze 0.20 mm: 3 ściany, Gyroid 15%, Scarf Joint, 90 mm/s, przysp. 3500 — idealne na noc!",
        "watch_out": "Wolniejszy od Standardu, ale zero ghostingu, równe ściany i wyraźnie cichsza praca drukarki.",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "3", "top_shell_layers": "5", "top_shell_thickness": "1.0", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "seam_slope_type": "contour", "seam_position": "aligned",
            "outer_wall_speed": ["90"], "inner_wall_speed": ["160"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["110"], "initial_layer_speed": ["35"],
            "default_acceleration": ["3500"], "outer_wall_acceleration": ["2200"],
            "travel_short_distance_acceleration": ["4000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_020_2_daily_gold": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [2/7] Daily Golden Standard @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Najlepszy codzienny zamiennik fabrycznego 0.20mm Standard: Gyroid 15% (zero zahaczania!), Arachne, stopa słonia 0.1 mm, szybkie przejazdy.",
        "watch_out": "100% bezpieczny profil na 90% codziennych wydruków z PLA Basic, PLA Matte i PETG.",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "2", "top_shell_layers": "4", "top_shell_thickness": "0.8", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["160"], "inner_wall_speed": ["260"], "sparse_infill_speed": ["260"],
            "internal_solid_infill_speed": ["240"], "top_surface_speed": ["150"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6500"], "outer_wall_acceleration": ["4000"],
            "travel_short_distance_acceleration": ["6000"], "infill_wall_overlap": "20%",
            "top_surface_pattern": "monotonicline", "seam_position": "aligned",
        },
    },
    "proc_020_3_petg_clean": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [3/7] PETG Zero-Stringing Clean @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Specjalnie pod PETG Basic: Gyroid 15% + omijanie ścian (reduce_crossing_wall), 3 ściany, spokojne nawisy i 1. warstwa 35 mm/s.",
        "watch_out": "Łącz z wysuszonym PETG Basic [1/4] lub [2/4] — likwiduje pajęczynę i gluty na dyszy!",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.24",
            "wall_loops": "3", "top_shell_layers": "4", "top_shell_thickness": "0.8", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "reduce_crossing_wall": "1",
            "outer_wall_speed": ["120"], "inner_wall_speed": ["180"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["120"], "bridge_speed": ["45"], "initial_layer_speed": ["35"],
            "enable_overhang_speed": ["1"], "overhang_2_4_speed": ["45"], "overhang_3_4_speed": ["30"], "overhang_4_4_speed": ["20"],
            "default_acceleration": ["5000"], "outer_wall_acceleration": ["3500"],
            "travel_short_distance_acceleration": ["5000"], "infill_wall_overlap": "22%",
        },
    },
    "proc_020_4_ironed_top": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [4/7] Ironed Glass-Smooth Tops @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Włączone prasowanie górnych powierzchni (Ironing 35 mm/s, flow 15%) — płaskie wieczka, tabliczki i obudowy są gładkie jak plastik z wtryskarki!",
        "watch_out": "Najlepiej działa na PLA Basic i PLA Matte; przy PETG może lekko ciągnąć nitki na prasowaniu.",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "3", "top_shell_layers": "5", "top_shell_thickness": "1.0", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "ironing_type": "top", "ironing_flow": "15%", "ironing_speed": "35", "ironing_spacing": "0.15",
            "outer_wall_speed": ["140"], "inner_wall_speed": ["230"], "sparse_infill_speed": ["250"],
            "top_surface_speed": ["130"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6000"], "outer_wall_acceleration": ["3800"],
            "travel_short_distance_acceleration": ["6000"], "top_surface_pattern": "monotonicline",
        },
    },
    "proc_020_5_strong_tech": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [5/7] Heavy Duty Structural (4 Walls) @BBL A1M",
        "parent_name": "0.20mm Strength @BBL A1M",
        "fallback_bid": "GP046",
        "desc": "4 ściany (1.7 mm!), 5 górnych i dolnych warstw, Gyroid 25%, spokojne 110 mm/s — wysoka wytrzymałość!",
        "watch_out": "Zużywa ~40% więcej plastiku — idealny pod uchwyty, zębatki, części warsztatowe i do auta.",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "4", "top_shell_layers": "5", "top_shell_thickness": "1.0", "bottom_shell_layers": "5",
            "sparse_infill_density": "25%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "outer_wall_speed": ["110"], "inner_wall_speed": ["170"], "sparse_infill_speed": ["190"],
            "internal_solid_infill_speed": ["180"], "top_surface_speed": ["120"], "bridge_speed": ["40"],
            "initial_layer_speed": ["40"], "default_acceleration": ["5000"], "outer_wall_acceleration": ["3500"],
            "travel_short_distance_acceleration": ["5000"], "infill_wall_overlap": "25%",
        },
    },
    "proc_020_6_extreme_tough": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [6/7] Extreme Armor (6 Walls 40%) @BBL A1M",
        "parent_name": "0.20mm Strength @BBL A1M",
        "fallback_bid": "GP046",
        "desc": "Maksymalna pancerność: 6 ścian (~2.5 mm litego pancerza!), 6 górnych/dolnych warstw, Gyroid 40%, 100 mm/s!",
        "watch_out": "Ciężki i wolniejszy — pod elementy mocno obciążone mechanicznie (narzędzia, haki, uchwyty rowerowe/samochodowe).",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "6", "top_shell_layers": "6", "top_shell_thickness": "1.2", "bottom_shell_layers": "6",
            "sparse_infill_density": "40%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "outer_wall_speed": ["100"], "inner_wall_speed": ["150"], "sparse_infill_speed": ["170"],
            "internal_solid_infill_speed": ["160"], "top_surface_speed": ["110"], "bridge_speed": ["35"],
            "initial_layer_speed": ["35"], "default_acceleration": ["4500"], "outer_wall_acceleration": ["3000"],
            "travel_short_distance_acceleration": ["4500"], "infill_wall_overlap": "25%",
        },
    },
    "proc_020_7_fast_express": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [7/7] Fast Express (Quality+) @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Najszybsze czyste 0.20 mm: Crosshatch 12%, 4 górne warstwy (0.8 mm), 200 mm/s, przysp. 8000 — ~25% szybciej bez dziur.",
        "watch_out": "Dla PLA Silk i wystawówek lepiej wybrać [1/7] lub 0.16mm [1/5].",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "2", "top_shell_layers": "4", "top_shell_thickness": "0.8", "bottom_shell_layers": "3",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "crosshatch",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["200"], "inner_wall_speed": ["300"], "sparse_infill_speed": ["300"],
            "internal_solid_infill_speed": ["280"], "top_surface_speed": ["180"], "initial_layer_speed": ["60"],
            "default_acceleration": ["8000"], "outer_wall_acceleration": ["5500"],
            "travel_short_distance_acceleration": ["8000"], "infill_wall_overlap": "20%",
        },
    },
    "proc_020_8_tpu_flex": {
        "height": "0.20 mm",
        "bambu_name": "0.20mm [8/8] TPU Flexible Clean (Zero Stringing) @BBL A1M",
        "parent_name": "0.20mm Standard @BBL A1M",
        "fallback_bid": "GP000",
        "desc": "Dedykowany profil 0.4 mm pod Bambu TPU: równe 50–60 mm/s (brak skoków ciśnienia!), 3 ściany, Gyroid 15%, unikanie przejazdów przez ściany (zero nitek!).",
        "watch_out": "Łącz z Bambu TPU for AMS, 95A HF, 95A lub 90A; zmieniając liczbę ścian i % Gyroid regulujesz miękkość wydruku!",
        "process_ov": {
            "layer_height": "0.2", "initial_layer_print_height": "0.2",
            "wall_loops": "3", "top_shell_layers": "5", "top_shell_thickness": "1.0", "bottom_shell_layers": "4",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "reduce_crossing_wall": "1", "max_travel_detour_distance": "100%",
            "seam_position": "aligned",
            "outer_wall_speed": ["50"], "inner_wall_speed": ["60"], "sparse_infill_speed": ["60"],
            "internal_solid_infill_speed": ["55"], "top_surface_speed": ["45"], "bridge_speed": ["25"],
            "initial_layer_speed": ["25"], "default_acceleration": ["2000"], "outer_wall_acceleration": ["1500"],
            "travel_short_distance_acceleration": ["3500"], "infill_wall_overlap": "20%",
        },
    },

    # ================= 0.24 mm (5 TIERS: 1-5) =================
    "proc_024_1_solid_boxes": {
        "height": "0.24 mm",
        "bambu_name": "0.24mm [1/5] Solid Boxes & Enclosures @BBL A1M",
        "parent_name": "0.24mm Draft @BBL A1M",
        "fallback_bid": "GP047",
        "desc": "Sztywne, estetyczne pudełka i obudowy: 3 ściany 0.45 mm, Gyroid 15%, 4 górne warstwy (0.96 mm), 140 mm/s.",
        "watch_out": "Świetna równowaga między solidnością a szybkością na większych użytkowych projektach.",
        "process_ov": {
            "layer_height": "0.24", "initial_layer_print_height": "0.24",
            "wall_loops": "3", "outer_wall_line_width": "0.45", "inner_wall_line_width": "0.46",
            "top_shell_layers": "4", "top_shell_thickness": "0.96", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["140"], "inner_wall_speed": ["230"], "sparse_infill_speed": ["250"],
            "top_surface_speed": ["150"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6500"], "outer_wall_acceleration": ["4200"],
            "travel_short_distance_acceleration": ["6500"], "infill_wall_overlap": "22%",
        },
    },
    "proc_024_2_gridfinity": {
        "height": "0.24 mm",
        "bambu_name": "0.24mm [2/5] Fast Gridfinity & Organizers @BBL A1M",
        "parent_name": "0.24mm Draft @BBL A1M",
        "fallback_bid": "GP047",
        "desc": "Błyskawiczne pojemniki i organizery: 2 szersze ściany (0.45/0.48), Crosshatch 12%, 4 górne (0.96 mm), 190 mm/s.",
        "watch_out": "~35% szybciej niż 0.20 mm Standard przy świetnej sztywności ścianek pudełek.",
        "process_ov": {
            "layer_height": "0.24", "initial_layer_print_height": "0.24",
            "wall_loops": "2", "outer_wall_line_width": "0.45", "inner_wall_line_width": "0.48",
            "top_shell_layers": "4", "top_shell_thickness": "0.96", "bottom_shell_layers": "3",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "crosshatch",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["190"], "inner_wall_speed": ["280"], "sparse_infill_speed": ["300"],
            "top_surface_speed": ["180"], "initial_layer_speed": ["55"],
            "default_acceleration": ["8000"], "outer_wall_acceleration": ["5500"],
            "travel_short_distance_acceleration": ["8000"], "infill_wall_overlap": "22%",
        },
    },
    "proc_024_3_petg_func": {
        "height": "0.24 mm",
        "bambu_name": "0.24mm [3/5] PETG Clean Functional @BBL A1M",
        "parent_name": "0.24mm Draft @BBL A1M",
        "fallback_bid": "GP047",
        "desc": "Szybszy czysty PETG do większych części: 3 ściany 0.45 mm, Gyroid 15%, reduce_crossing_wall=1, wolne nawisy, 125 mm/s.",
        "watch_out": "Oszczędza ~25% czasu vs 0.20mm PETG przy zachowaniu braku nitek i glutów!",
        "process_ov": {
            "layer_height": "0.24", "initial_layer_print_height": "0.24",
            "wall_loops": "3", "outer_wall_line_width": "0.45", "inner_wall_line_width": "0.46",
            "top_shell_layers": "4", "top_shell_thickness": "0.96", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "reduce_crossing_wall": "1",
            "outer_wall_speed": ["125"], "inner_wall_speed": ["185"], "sparse_infill_speed": ["200"],
            "top_surface_speed": ["125"], "bridge_speed": ["45"], "initial_layer_speed": ["35"],
            "enable_overhang_speed": ["1"], "overhang_2_4_speed": ["45"], "overhang_3_4_speed": ["30"], "overhang_4_4_speed": ["20"],
            "default_acceleration": ["5000"], "outer_wall_acceleration": ["3500"],
            "travel_short_distance_acceleration": ["5000"], "infill_wall_overlap": "22%",
        },
    },
    "proc_024_4_strong": {
        "height": "0.24 mm",
        "bambu_name": "0.24mm [4/5] Heavy Duty Structural (4 Walls) @BBL A1M",
        "parent_name": "0.24mm Draft @BBL A1M",
        "fallback_bid": "GP047",
        "desc": "Duże mocne części konstrukcyjne: 4 grube ściany (1.8 mm!), Gyroid 25%, 5 górnych warstw (1.2 mm), 130 mm/s.",
        "watch_out": "Szybszy niż pancerny 0.20 mm dzięki grubszej warstwie, nadal bardzo wytrzymały pod PETG/PLA+.",
        "process_ov": {
            "layer_height": "0.24", "initial_layer_print_height": "0.24",
            "wall_loops": "4", "outer_wall_line_width": "0.45", "inner_wall_line_width": "0.46",
            "top_shell_layers": "5", "top_shell_thickness": "1.2", "bottom_shell_layers": "4",
            "sparse_infill_density": "25%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "outer_wall_speed": ["130"], "inner_wall_speed": ["200"], "sparse_infill_speed": ["220"],
            "top_surface_speed": ["135"], "bridge_speed": ["45"], "initial_layer_speed": ["40"],
            "default_acceleration": ["5500"], "outer_wall_acceleration": ["3800"],
            "travel_short_distance_acceleration": ["5500"], "infill_wall_overlap": "25%",
        },
    },
    "proc_024_5_lightning": {
        "height": "0.24 mm",
        "bambu_name": "0.24mm [5/5] Fast Light-Weight (Lightning) @BBL A1M",
        "parent_name": "0.24mm Draft @BBL A1M",
        "fallback_bid": "GP047",
        "desc": "Oszczędność filamentu i czasu na dużych ozdobach/osłonach: 2 ściany 0.46 mm, Lightning 15%, 4 górne warstwy (0.96 mm), 210 mm/s.",
        "watch_out": "Zużywa minimalną ilość plastiku w środku (wypełnienie rośnie tylko pod górą) — nie do ciężkich obciążeń.",
        "process_ov": {
            "layer_height": "0.24", "initial_layer_print_height": "0.24",
            "wall_loops": "2", "outer_wall_line_width": "0.46", "inner_wall_line_width": "0.48",
            "top_shell_layers": "4", "top_shell_thickness": "0.96", "bottom_shell_layers": "2",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "lightning",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["210"], "inner_wall_speed": ["290"], "sparse_infill_speed": ["300"],
            "top_surface_speed": ["190"], "bridge_speed": ["75"], "initial_layer_speed": ["60"],
            "default_acceleration": ["8500"], "outer_wall_acceleration": ["6000"],
            "travel_short_distance_acceleration": ["8500"], "infill_wall_overlap": "25%",
            "ensure_vertical_shell_thickness": "enabled",
        },
    },

    # ================= 0.28 mm (5 TIERS: 1-5 — MAX SAFE ON 0.4 mm!) =================
    "proc_028_1_solid_fast": {
        "height": "0.28 mm",
        "bambu_name": "0.28mm [1/5] Solid Fast Everyday (Gyroid) @BBL A1M",
        "parent_name": "0.28mm Extra Draft @BBL A1M",
        "fallback_bid": "GP048",
        "desc": "Gruba, ale wciąż solidna warstwa 0.28 mm (70% dyszy): 3 ściany 0.46 mm, Gyroid 15%, 3 górne (0.84 mm), 160 mm/s.",
        "watch_out": "Bardzo mocny i szybki na dużych prostych bryłach (podstawki, wsporniki, duże pudła).",
        "process_ov": {
            "layer_height": "0.28", "initial_layer_print_height": "0.26",
            "wall_loops": "3", "outer_wall_line_width": "0.46", "inner_wall_line_width": "0.48",
            "top_shell_layers": "3", "top_shell_thickness": "0.84", "bottom_shell_layers": "3",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["160"], "inner_wall_speed": ["250"], "sparse_infill_speed": ["260"],
            "top_surface_speed": ["160"], "bridge_speed": ["65"], "initial_layer_speed": ["50"],
            "default_acceleration": ["7000"], "outer_wall_acceleration": ["4800"],
            "travel_short_distance_acceleration": ["7500"], "infill_wall_overlap": "25%",
            "ensure_vertical_shell_thickness": "enabled",
        },
    },
    "proc_028_2_strong_brackets": {
        "height": "0.28 mm",
        "bambu_name": "0.28mm [2/5] Strong Brackets Fast (4 Walls) @BBL A1M",
        "parent_name": "0.28mm Extra Draft @BBL A1M",
        "fallback_bid": "GP048",
        "desc": "Najszybszy profil pod grube wsporniki i uchwyty: 4 ściany 0.46 mm (1.84 mm!), Gyroid 25%, 4 górne (1.12 mm), 145 mm/s.",
        "watch_out": "Grubsze warstwy sklejają się mocniej termicznie — świetny na robocze części techniczne z PLA+ i PETG!",
        "process_ov": {
            "layer_height": "0.28", "initial_layer_print_height": "0.26",
            "wall_loops": "4", "outer_wall_line_width": "0.46", "inner_wall_line_width": "0.48",
            "top_shell_layers": "4", "top_shell_thickness": "1.12", "bottom_shell_layers": "4",
            "sparse_infill_density": "25%", "sparse_infill_pattern": "gyroid",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.12",
            "outer_wall_speed": ["145"], "inner_wall_speed": ["210"], "sparse_infill_speed": ["230"],
            "top_surface_speed": ["145"], "bridge_speed": ["55"], "initial_layer_speed": ["45"],
            "default_acceleration": ["6000"], "outer_wall_acceleration": ["4200"],
            "travel_short_distance_acceleration": ["6500"], "infill_wall_overlap": "25%",
            "ensure_vertical_shell_thickness": "enabled",
        },
    },
    "proc_028_3_proto_sealed": {
        "height": "0.28 mm",
        "bambu_name": "0.28mm [3/5] Express Prototype (Sealed) @BBL A1M",
        "parent_name": "0.28mm Extra Draft @BBL A1M",
        "fallback_bid": "GP048",
        "desc": "2 ściany 0.46 mm (zero szpar na nawisach!), Lightning 15%, 3 górne warstwy (0.84 mm), 200 mm/s — ~50% szybciej niż 0.20 mm!",
        "watch_out": "Wyraźne warstwy (do przymiarek i prototypów); nie do dużych obciążeń mechanicznych.",
        "process_ov": {
            "layer_height": "0.28", "initial_layer_print_height": "0.28",
            "wall_loops": "2", "outer_wall_line_width": "0.46", "inner_wall_line_width": "0.48",
            "top_shell_layers": "3", "top_shell_thickness": "0.84", "bottom_shell_layers": "2",
            "sparse_infill_density": "15%", "sparse_infill_pattern": "lightning",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["200"], "inner_wall_speed": ["290"], "sparse_infill_speed": ["300"],
            "top_surface_speed": ["190"], "bridge_speed": ["75"], "initial_layer_speed": ["60"],
            "default_acceleration": ["8500"], "outer_wall_acceleration": ["6000"],
            "travel_short_distance_acceleration": ["8500"], "infill_wall_overlap": "25%",
            "ensure_vertical_shell_thickness": "enabled",
        },
    },
    "proc_028_4_turbo_draft": {
        "height": "0.28 mm",
        "bambu_name": "0.28mm [4/5] Turbo Draft (Quick Fit Check) @BBL A1M",
        "parent_name": "0.28mm Extra Draft @BBL A1M",
        "fallback_bid": "GP048",
        "desc": "Najszybszy jeszcze szczelny profil na dyszę 0.4 mm: 0.28 mm, 2 ściany 0.46 mm, Lightning 12%, 3 górne, 190 mm/s (limit 26 mm³/s), przysp. 7500.",
        "watch_out": "Wyłącznie do błyskawicznych przymiarek z PLA Basic/HS — na PETG użyj [1/5] lub 0.20mm [3/7].",
        "process_ov": {
            "layer_height": "0.28", "initial_layer_print_height": "0.28",
            "wall_loops": "2", "outer_wall_line_width": "0.46", "inner_wall_line_width": "0.48",
            "top_shell_layers": "3", "top_shell_thickness": "0.84", "bottom_shell_layers": "2",
            "sparse_infill_density": "12%", "sparse_infill_pattern": "lightning",
            "wall_generator": "arachne", "elefant_foot_compensation": "0.1",
            "outer_wall_speed": ["190"], "inner_wall_speed": ["190"], "sparse_infill_speed": ["190"],
            "top_surface_speed": ["180"], "bridge_speed": ["80"], "initial_layer_speed": ["65"],
            "default_acceleration": ["7500"], "outer_wall_acceleration": ["5000"],
            "travel_short_distance_acceleration": ["8000"], "infill_wall_overlap": "15%",
            "ensure_vertical_shell_thickness": "enabled",
        },
    },
    "proc_028_5_vase_mode": {
        "height": "0.28 mm",
        "bambu_name": "0.28mm [5/5] Vase Mode Spiral Thick Wall @BBL A1M",
        "parent_name": "0.28mm Extra Draft @BBL A1M",
        "fallback_bid": "GP048",
        "desc": "Tryb wazy bez szwu Z (spiral_mode=1): jedna GRUBA wodoodporna ścianka 0.65 mm, 4 warstwy dna, 0% wypełnienia, płynne 80 mm/s!",
        "watch_out": "TYLKO do pojedynczych modeli wazonowych (bez osobnych filarów i bez zamkniętej góry)!",
        "process_ov": {
            "layer_height": "0.28", "initial_layer_print_height": "0.28",
            "spiral_mode": "1", "wall_loops": "1",
            "outer_wall_line_width": "0.65", "line_width": "0.65",
            "top_shell_layers": "0", "top_shell_thickness": "0", "bottom_shell_layers": "4",
            "sparse_infill_density": "0%",
            "outer_wall_speed": ["80"], "initial_layer_speed": ["45"],
            "default_acceleration": ["3500"], "outer_wall_acceleration": ["2500"],
            "travel_short_distance_acceleration": ["4000"],
        },
    },
}

# Tag default 0.4 mm profiles and merge 0.2 mm, 0.6 mm, 0.8 mm nozzle suites (124 total)
for _spec_item in PROCESS_PRESET_SPECS.values():
    _spec_item.setdefault("nozzle", "0.4")

try:
    from .nozzle_profiles import EXTRA_NOZZLE_PROCESS_SPECS as _EXTRA_NOZZLE_SPECS
    PROCESS_PRESET_SPECS.update(_EXTRA_NOZZLE_SPECS)
except Exception:
    pass


def _apply_fullspeed_tree_antiknock_to_all_profiles(
    process_specs: Dict[str, Dict[str, Any]],
    filament_specs: Dict[str, Dict[str, Any]],
) -> None:
    """
    Bake ZERO-SLOWDOWN anti-tree-support-breakage engineering into EVERY SpoolPilot
    process profile (119/119 non-vase) and EVERY filament profile (27/27) without
    reducing ANY print, support, or travel speed or acceleration:
      - Process profiles: non-crossing infill (never grid/triangles/cubic),
        reduce_crossing_wall="1", support_type="tree(auto)", support_style="tree_strong",
        tree_support_wall_count="2", nozzle-matched branch diameter (2 / 2.8-3 / 3.5 / 4 mm),
        6 deg flared trunk angle, 6-8 mm tree brim, 2 interface top layers & clean top Z-distance.
      - Filament profiles: full-speed Spiral Lift Z-Hop (0.5 mm PLA / 0.6 mm PETG+composites)
        and 0.4 mm Slope Lift on soft TPU so the nozzle clears curled tree tips with 0% speed loss.
    """
    _CROSSING_INFILLS = {"grid", "triangles", "cubic", "tri-hexagon"}
    for spec in process_specs.values():
        ov = spec.setdefault("process_ov", {})
        if str(ov.get("spiral_mode") or "0") == "1":
            continue  # Vase mode cannot use infill or supports
        if str(ov.get("sparse_infill_pattern") or "").lower() in _CROSSING_INFILLS:
            ov["sparse_infill_pattern"] = "gyroid"
        noz = str(spec.get("nozzle") or "0.4")
        try:
            lh = float(str(ov.get("layer_height") or "0.20"))
        except ValueError:
            lh = 0.20

        if noz == "0.2":
            branch_diam = "2"
            brim_w = "6"
        elif noz == "0.6":
            branch_diam = "3.5"
            brim_w = "8"
        elif noz == "0.8":
            branch_diam = "4"
            brim_w = "8"
        else:
            branch_diam = "2.8" if lh <= 0.12 else "3"
            brim_w = "8"

        if lh <= 0.08:
            z_dist = "0.12"
        elif lh <= 0.12:
            z_dist = "0.16"
        elif lh <= 0.16:
            z_dist = "0.20"
        elif lh <= 0.24:
            z_dist = "0.22"
        elif lh <= 0.36:
            z_dist = "0.26"
        else:
            z_dist = "0.30"

        ov["reduce_crossing_wall"] = "1"
        ov["support_type"] = "tree(auto)"
        ov["support_style"] = "tree_strong"
        ov["tree_support_wall_count"] = "2"
        ov["tree_support_branch_diameter"] = branch_diam
        ov["tree_support_branch_diameter_angle"] = "6"
        ov["tree_support_brim_width"] = brim_w
        ov.setdefault("support_interface_top_layers", "2")
        ov.setdefault("support_top_z_distance", z_dist)

    for fid, fspec in filament_specs.items():
        fov = fspec.setdefault("filament_ov", {})
        fk = fid.lower()
        if "tpu" in fk and "ams" not in fk:
            fov.setdefault("filament_z_hop", ["0.4"])
            fov.setdefault("filament_z_hop_types", ["Slope Lift"])
        elif any(tag in fk for tag in ("petg", "_cf", "wood", "glow", "tpu_for_ams")):
            fov.setdefault("filament_z_hop", ["0.6"])
            fov.setdefault("filament_z_hop_types", ["Spiral Lift"])
        else:
            fov.setdefault("filament_z_hop", ["0.5"])
            fov.setdefault("filament_z_hop_types", ["Spiral Lift"])


_apply_fullspeed_tree_antiknock_to_all_profiles(PROCESS_PRESET_SPECS, FILAMENT_PRESET_SPECS)


# Filaments that MUST NOT be exposed to 0.2 mm nozzles (fibers/wood/glow/abrasives/flexible TPU)
_NO_02_NOZZLE_FILAMENTS = frozenset({
    "tuned_pla_wood_marble",
    "tuned_pla_cf",
    "tuned_pla_glow",
    "tuned_petg_cf",
    "tuned_tpu_for_ams",
    "tuned_tpu_95a_hf",
    "tuned_tpu_95a",
    "tuned_tpu_90a_soft",
})


def _normalize_tuned_catalog() -> None:
    """Normalizes all 24 filament specs & 120 nozzle process specs to real A1/A1 mini hardware limits.

    - Ensures PLA textured_plate_temp >= 60°C (62°C default) to avoid open-frame warp shock.
    - Adds explicit Smooth PEI (hot_plate_temp*) and SuperTack/Cool (cool_plate_temp*) temps to all 24 filaments.
    - Caps process speeds to real hotend volumetric flow limits per nozzle (0.2<=7.5, 0.4<=26, 0.6<=30, 0.8<=32 mm³/s).
    - Caps bed-slinger accelerations (default<=7500, travel_short<=8000, outer_wall<=5000 mm/s²).
    - Sets infill_wall_overlap to 15% on quality/daily/draft profiles (no bleed-through) while keeping 25% on structural.
    """
    # 1. Filament plate temperatures (Textured PEI + Smooth PEI + SuperTack + Cool Plate)
    # Aligned with official bambulab/BambuStudio rules:
    # - PETG disables Cool Plate (0°C) and uses SuperTack 70°C / Smooth PEI 70°C
    # - PLA Silk & TPU disable SuperTack (0°C); PLA-CF uses SuperTack 50°C / Cool 45°C
    for pid, fspec in FILAMENT_PRESET_SPECS.items():
        fov = fspec.get("filament_ov")
        if not isinstance(fov, dict):
            continue
        pl = pid.lower()
        if "tpu" in pl:
            fov.setdefault("hot_plate_temp", ["30"])
            fov.setdefault("hot_plate_temp_initial_layer", ["30"])
            fov.setdefault("supertack_plate_temp", ["0"])
            fov.setdefault("supertack_plate_temp_initial_layer", ["0"])
            fov.setdefault("cool_plate_temp", ["30"])
            fov.setdefault("cool_plate_temp_initial_layer", ["30"])
        elif "petg" in pl:
            fov.setdefault("hot_plate_temp", ["70"])
            fov.setdefault("hot_plate_temp_initial_layer", ["70"])
            fov.setdefault("supertack_plate_temp", ["70"])
            fov.setdefault("supertack_plate_temp_initial_layer", ["70"])
            fov.setdefault("cool_plate_temp", ["0"])
            fov.setdefault("cool_plate_temp_initial_layer", ["0"])
        else:
            tex = fov.get("textured_plate_temp")
            if isinstance(tex, list) and tex:
                try:
                    if float(tex[0]) < 60:
                        fov["textured_plate_temp"] = ["62"]
                except (TypeError, ValueError):
                    pass
            smooth_t = "65" if "glow" in pl else "60"
            if "silk" in pl:
                st_t, cool_t = "0", "35"
            elif "pla_cf" in pl:
                st_t, cool_t = "50", "45"
            else:
                st_t, cool_t = "45", "35"
            fov.setdefault("hot_plate_temp", [smooth_t])
            fov.setdefault("hot_plate_temp_initial_layer", [smooth_t])
            fov.setdefault("supertack_plate_temp", [st_t])
            fov.setdefault("supertack_plate_temp_initial_layer", [st_t])
            fov.setdefault("cool_plate_temp", [cool_t])
            fov.setdefault("cool_plate_temp_initial_layer", [cool_t])

    # 2. Process speeds, volumetric ceilings, bed-slinger accels, and infill-wall overlap
    nozzle_max_flow = {"0.2": 7.5, "0.4": 26.0, "0.6": 30.0, "0.8": 32.0}
    nozzle_def_width = {"0.2": 0.22, "0.4": 0.44, "0.6": 0.65, "0.8": 0.85}
    accel_caps = {
        "default_acceleration": 7500,
        "travel_short_distance_acceleration": 8000,
        "outer_wall_acceleration": 5000,
    }
    structural_tokens = (
        "strong", "strength", "armor", "bracket", "heavy", "mount",
        "mech", "gear", "petg", "tough", "struct", "func", "tpu", "enclosure",
    )

    def _read_num(val: Any) -> Optional[float]:
        raw = val[0] if isinstance(val, list) and val else val
        try:
            return float(str(raw).replace("%", "").strip())
        except (TypeError, ValueError):
            return None

    def _write_int(container: Dict[str, Any], key: str, value: int) -> None:
        container[key] = [str(value)] if isinstance(container.get(key), list) else str(value)

    for pid, pspec in PROCESS_PRESET_SPECS.items():
        pov = pspec.get("process_ov")
        if not isinstance(pov, dict):
            continue
        nozzle = str(pspec.get("nozzle", "0.4"))
        lh = _read_num(pov.get("layer_height")) or 0.20
        max_flow = nozzle_max_flow.get(nozzle, 26.0)
        def_w = nozzle_def_width.get(nozzle, 0.44)

        w_outer = _read_num(pov.get("outer_wall_line_width")) or _read_num(pov.get("line_width")) or def_w
        w_inner = _read_num(pov.get("inner_wall_line_width")) or _read_num(pov.get("line_width")) or def_w
        w_infill = _read_num(pov.get("sparse_infill_line_width")) or w_inner

        for skey, width in (
            ("sparse_infill_speed", w_infill),
            ("internal_solid_infill_speed", w_inner),
            ("inner_wall_speed", w_inner),
            ("outer_wall_speed", w_outer),
            ("top_surface_speed", w_outer),
        ):
            if skey not in pov:
                continue
            cur = _read_num(pov[skey])
            if cur is None:
                continue
            cap = int((max_flow / max(lh * width, 1e-6)) // 5) * 5
            cap = max(20, cap)
            if cur > cap:
                _write_int(pov, skey, cap)

        # Keep outer wall <= inner wall speed after volumetric clamping for uniform sheen
        if "outer_wall_speed" in pov and "inner_wall_speed" in pov:
            o_spd = _read_num(pov["outer_wall_speed"])
            i_spd = _read_num(pov["inner_wall_speed"])
            if o_spd is not None and i_spd is not None and o_spd > i_spd:
                _write_int(pov, "outer_wall_speed", int(i_spd))

        # Bed-slinger acceleration caps
        for akey, acap in accel_caps.items():
            if akey not in pov:
                continue
            cur_a = _read_num(pov[akey])
            if cur_a is not None and cur_a > acap:
                _write_int(pov, akey, acap)

        # Infill-wall overlap: 25% on structural profiles, 15% on visual/daily/draft profiles
        if "infill_wall_overlap" in pov:
            tag = f"{pid} {pspec.get('bambu_name', '')}".lower()
            is_structural = any(tok in tag for tok in structural_tokens)
            if not is_structural:
                pov["infill_wall_overlap"] = "15%"


_normalize_tuned_catalog()


# ---------------------------------------------------------------------------
# Bambu Studio open project detector
# ---------------------------------------------------------------------------

def detect_bambu_studio_project() -> Optional[str]:
    """Finds the most recently opened .3mf project in Bambu Studio (from temp/conf)."""
    # 1. Check active bamboo_model lock folders belonging to running bambu-studio
    temp_root = Path(tempfile.gettempdir()) / "bamboo_model"
    candidates: List[Tuple[float, str]] = []
    if temp_root.exists():
        for origin_file in temp_root.rglob("origin.txt"):
            try:
                path_str = origin_file.read_text(encoding="utf-8", errors="ignore").strip()
                if path_str and os.path.isfile(path_str) and "antigravity" not in path_str.lower():
                    mtime = origin_file.stat().st_mtime
                    candidates.append((mtime, path_str))
            except OSError:
                continue
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]

    # 2. Fallback to BambuStudio.conf recent_projects -> 001 (via _read_bambu_conf which strips MD5 footer)
    try:
        data = _read_bambu_conf()
        if isinstance(data, dict):
            recent = data.get("recent_projects")
            if isinstance(recent, dict):
                first = recent.get("001")
                if isinstance(first, str) and first and os.path.isfile(first):
                    return first
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# G-code Surgical Transformation Helpers
# ---------------------------------------------------------------------------

ULTRA_START_GCODE_NO_AMS = """;===== machine: A1 mini (Ultra Fast Start - Bez AMS) =====
M1002 gcode_claim_action : 2
M1002 set_filament_type:{filament_type[initial_no_support_extruder]}
G392 S0 ; turn off clog detect
M982.2 S1 ; turn on cog noise reduction
M140 S[bed_temperature_initial_layer_single]
M104 S140 ; preheat nozzle below ooze temp
G90
M83
M204 S10000
M975 S1
M190 S[bed_temperature_initial_layer_single] ; stabilize bed before Z-homing (no post-home dual heating)
M109 S140 ; ensure clean 140C nozzle for accurate G28 T145
M1002 gcode_claim_action : 13
G28 T145 ; clean home on heated bed
G29.2 S1 ; enable stored bed mesh
G1 X10 Y2 Z5 F18000
M1002 gcode_claim_action : 2
M109 S{nozzle_temperature_initial_layer[initial_extruder]} ; heat nozzle only after homing (zero ooze wait)
{if curr_bed_type=="Textured PEI Plate"}
G29.1 Z{-0.02}
{endif}
M1002 gcode_claim_action : 0
G1 X10 Y2 Z0.3 F18000
G92 E0
G1 X85 E7 F1800
G1 X92 F18000
G92 E0
M975 S1
"""


def _remove_section(text: str, start_pat: str, end_pat: str, replacement: str = "") -> Tuple[str, bool]:
    new_text, count = re.subn(start_pat + r".*?" + end_pat, replacement, text, flags=re.S)
    return new_text, count > 0


def _mute_m1006(text: str) -> Tuple[str, int]:
    lines = text.splitlines(keepends=True)
    out = []
    removed = 0
    for l in lines:
        if re.match(r"^\s*M1006\b", l):
            removed += 1
            continue
        out.append(l)
    return "".join(out), removed


def _replace_initial_flush(start_gcode: str, e1: int, e2: int, tag: str) -> Tuple[str, int]:
    """
    Safely trims Bambu's two-stage initial old-filament purge ('G1 E50 F200' + second 'G1 E50 F...')
    across A1 mini templates (F200 + F{...}), full-size A1 templates (two F200 lines), and raw
    sliced .gcode files (F200 + F<numeric>), while ALWAYS keeping Bambu's clog-safe F200 feedrate
    on Step 1 instead of bumping to F250/F300!
    """
    g = start_gcode
    total_hits = 0

    # Stage 1: first 'G1 E50 F200' -> keep F200 (lower extrusion speed to avoid clog on 0.2mm / PETG)
    g, n1 = re.subn(r"\bG1 E50 F200\b", f"G1 E{e1} F200 ; ({tag}) flush 1", g, count=1)
    total_hits += n1

    # Stage 2a: template placeholder 'G1 E50 F{...}' (A1 mini)
    g, n2 = re.subn(r"\bG1 E50 F\{", f"G1 E{e2} F{{", g, count=1)
    total_hits += n2

    if n2 == 0:
        # Stage 2b: full-size A1 has a SECOND 'G1 E50 F200' after M621, or raw .gcode has 'G1 E50 F<num>'
        g, n2b = re.subn(
            r"\bG1 E50 (F\d+(?:\.\d+)?)\b",
            rf"G1 E{e2} \1 ; ({tag}) flush 2",
            g,
            count=1,
        )
        total_hits += n2b

    return g, total_hits


_VIBRATION_SWEEP_RE = re.compile(
    r"(?:^[ \t]*G1\s+X\d+(?:\.\d+)?\s+Y-?\d+(?:\.\d+)?\s+F\d+[^\r\n]*\r?\n"
    r"(?:^[ \t]*(?:G1\s+Z[^\r\n]*|M400[^\r\n]*)\r?\n)*)?"
    r"^[ \t]*M970(?:\.\d+)?\b.*?M974\s+Q0\s+S2\s+P0"
    r"(?:\s*\r?\n\s*M970\.2[^\r\n]*\r?\n\s*M974\s+(?:Q\d+\s+)?S2[^\r\n]*)?",
    flags=re.S | re.M,
)


def _apply_turbo_start_ams(start_gcode: str) -> Tuple[str, List[str]]:
    """Surgically trims slow startup steps while preserving AMS M620/M621 load & G28/G29.2."""
    notes: List[str] = []
    g = start_gcode

    # 1. Mute start sound
    g, cnt = _mute_m1006(g)
    if cnt:
        notes.append(f"Usunięto melodię startową ({cnt} linii M1006)")

    # 2. Trim mech mode vibration sweep on BOTH A1 mini (X90) and full A1 (X128) (keep G28 Z / G29.2 S0 / G28 X!)
    g_new, n = _VIBRATION_SWEEP_RE.subn(
        "; (Turbo Start) Skipped vibration sweep M970/M974",
        g,
    )
    if n:
        g = g_new
        notes.append("Pominięto test wibracji M970/M974")

    # 3. Skip long nozzle wipe scrub
    g, ok = _remove_section(
        g,
        r";=====\s*wipe nozzle\s*=+",
        r";=====\s*wipe nozzle end\s*=+",
        "; (Turbo Start) Skipped long nozzle wipe\nM106 S0",
    )
    if ok:
        notes.append("Pominięto długie czyszczenie dyszy (wipe nozzle)")

    # 4. Skip dynamic extrusion / flow calibration block (M983/M984)
    g, ok = _remove_section(
        g,
        r"M1002 judge_flag extrude_cali_flag",
        r"M623\s*;\s*end of \"draw extrinsic para cali paint\"",
        "; (Turbo Start) Skipped dynamic flow calibration M983/M984",
    )
    if ok:
        notes.append("Pominięto kalibrację przepływu M983/M984")

    # 5. Shorten initial AMS flush E50 + E50 -> E18 + E12 at clog-safe F200 (still loads AMS cleanly!)
    g_new, hits = _replace_initial_flush(g, 18, 12, "Turbo Start")
    if hits:
        g = g_new
        notes.append("Skrócono początkowy flush z 100 mm do 30 mm przy bezpiecznym F200 (AMS zachowane!)")

    if not notes:
        notes.append("Brak standardowych bloków A1/A1 mini do wycięcia (plik ma niestandardowy start G-code)")
    return g, notes


def _apply_skip_nozzle_wipe(start_gcode: str) -> Tuple[str, List[str]]:
    g, ok = _remove_section(
        start_gcode,
        r";=====\s*wipe nozzle\s*=+",
        r";=====\s*wipe nozzle end\s*=+",
        "; (Preset) Skipped nozzle wipe\nM106 S0",
    )
    if ok:
        return g, ["Usunięto sekcję 'wipe nozzle'"]
    return start_gcode, ["Nie znaleziono sekcji 'wipe nozzle'"]


def _apply_half_flush(start_gcode: str) -> Tuple[str, List[str]]:
    g, n_main = _replace_initial_flush(start_gcode, 15, 10, "Poop Saver")
    g, n3 = re.subn(r"\bG1 E23\.7 F\{", "G1 E10 F{", g)
    if n_main + n3 > 0:
        return g, [f"Zmniejszono płukanie startowe przy bezpiecznym F200 ({n_main + n3} komend E)"]
    return start_gcode, ["Nie znaleziono standardowych komend flush (E50)"]


def _apply_no_prime_line(start_gcode: str, is_raw_gcode: bool = False) -> Tuple[str, List[str]]:
    # Full-size A1 (2026 template) comments out M109 in `nozzle load line` and puts the ONLY active M109
    # inside `extrude cali test`; preserve an explicit M109 when removing that section so the nozzle always heats!
    m_sec = re.search(
        r";=====\s*extrude cali test\s*=+.*?(?=;========turn off light|;=====\s*for Textured PEI)",
        start_gcode,
        flags=re.S,
    )
    need_wait = False
    if m_sec and re.search(r"^\s*M109\b", m_sec.group(0), flags=re.M):
        need_wait = True
    if need_wait:
        if is_raw_gcode:
            temps = [int(t) for t in re.findall(r"^\s*M10[49]\s+S(\d{3})\b", start_gcode, flags=re.M) if int(t) >= 175]
            wait_line = f"M109 S{temps[-1]}\n" if temps else ""
        else:
            wait_line = "M109 S{nozzle_temperature_initial_layer[initial_extruder]}\n"
    else:
        wait_line = ""
    g, ok = _remove_section(
        start_gcode,
        r";=====\s*extrude cali test\s*=+",
        r"(?=;========turn off light|;=====\s*for Textured PEI)",
        f"; (Preset) Skipped prime line\n{wait_line}",
    )
    if ok:
        return g, ["Usunięto linię rozruchową (extrude cali test)"]
    return start_gcode, ["Nie znaleziono sekcji linii rozruchowej"]


def _apply_short_prime_line(start_gcode: str, is_raw_gcode: bool = False, base_printer: str = "") -> Tuple[str, List[str]]:
    if is_raw_gcode:
        # Pick the LAST print temperature >= 175C (never the initial M104 S140 preheat!)
        temps = [int(t) for t in re.findall(r"^\s*M10[49]\s+S(\d{3})\b", start_gcode, flags=re.M) if int(t) >= 175]
        temp_line = f"M109 S{temps[-1]}\n" if temps else ""
    else:
        # Use M109 (wait) instead of M104 so full-size A1 (whose only active M109 is inside `extrude cali test`)
        # ALWAYS reaches print temperature before priming; on A1 mini (already at temp) M109 returns in 0 s.
        temp_line = "M109 S{nozzle_temperature_initial_layer[initial_extruder]}\n"
    env = _detect_printer_envelope(start_gcode, base_printer)
    prime_y = 2.0 if env.get("is_corexy") else (-0.5 if env["max_z"] >= 250.0 else -2.5)
    short_prime = (
        "; (Preset) Short 35mm prime line\n"
        "G90\nM83\n"
        "G0 Z5 F18000\n"
        f"{temp_line}"
        f"G0 X68 Y{prime_y:g} F30000\n"
        "G0 Z0.3 F18000\n"
        "G1 X103 E5 F1800\n"
        "G0 X108 Z0.2 F18000\n"
        "G0 Z5\nM400\n"
    )
    g, ok = _remove_section(
        start_gcode,
        r";=====\s*extrude cali test\s*=+",
        r"(?=;========turn off light|;=====\s*for Textured PEI)",
        short_prime,
    )
    if ok:
        return g, ["Zamieniono długą linię kalibracyjną na krótką linię prime 35 mm"]
    return start_gcode, ["Nie znaleziono sekcji linii rozruchowej"]


def _apply_disable_vibration_sweep(start_gcode: str) -> Tuple[str, List[str]]:
    # Matches both A1 mini (X90..M974 Q0 S2 P0) and full-size A1 (X128..M974 Q0 S2 P0 + optional M970.2/M974 S2),
    # anchored directly above M970 so earlier travel moves before AMS/homing are NEVER swallowed!
    g, n = _VIBRATION_SWEEP_RE.subn(
        "; (Preset) Skipped vibration sweep M970/M974",
        start_gcode,
    )
    if n:
        return g, ["Wyłączono test wibracji M970/M974"]
    return start_gcode, ["Nie znaleziono bloku testu wibracji M970/M974"]


def _apply_disable_flow_cal(start_gcode: str) -> Tuple[str, List[str]]:
    g, ok = _remove_section(
        start_gcode,
        r"M1002 judge_flag extrude_cali_flag",
        r"M623\s*;\s*end of \"draw extrinsic para cali paint\"",
        "; (Preset) Skipped dynamic flow calibration M983/M984",
    )
    if ok:
        return g, ["Wyłączono dynamiczną kalibrację przepływu M983/M984"]
    return start_gcode, ["Nie znaleziono sekcji kalibracji przepływu"]


def _apply_disable_abl(start_gcode: str) -> Tuple[str, List[str]]:
    # Full-size A1 (2026 template) places `M190 S[bed_temperature_initial_layer_single]` + `M109 S140`
    # INSIDE `;===== bed leveling =====`. Preserve those lines whenever the removed block contained M190
    # so full-size A1 NEVER skips waiting for the heated bed!
    m_abl = re.search(
        r";=====\s*bed leveling\s*=+.*?(?:;=====\s*home after wipe mouth end\s*=+|;=====\s*bed leveling end\s*=+)",
        start_gcode,
        flags=re.S,
    )
    bed_wait_prefix = ""
    if m_abl:
        abl_blk = m_abl.group(0)
        m_m190 = re.search(r"^\s*(M190\s+S[^\r\n]+)", abl_blk, flags=re.M)
        if m_m190 and not re.search(r"^\s*M190\s+S", start_gcode[: m_abl.start()], flags=re.M):
            bed_wait_prefix += m_m190.group(1).strip() + "\n"
            m_soak = re.search(
                r";\s*\(Preset\)\s*Bed Heat Soak[^\r\n]*\r?\nM400\r?\nG4\s+S\d+[^\r\n]*",
                abl_blk,
            )
            if m_soak:
                bed_wait_prefix += m_soak.group(0).strip() + "\n"
            m_m109_140 = re.search(r"^\s*(M109\s+S140[^\r\n]*)", abl_blk, flags=re.M)
            if m_m109_140:
                bed_wait_prefix += m_m109_140.group(1).strip() + "\n"
        else:
            m_soak = re.search(
                r";\s*\(Preset\)\s*Bed Heat Soak[^\r\n]*\r?\nM400\r?\nG4\s+S\d+[^\r\n]*",
                abl_blk,
            )
            if m_soak:
                bed_wait_prefix += m_soak.group(0).strip() + "\n"

    # Replace BOTH the conditional ABL block AND the conditional post-wipe G28 block
    # with an UNCONDITIONAL high-precision G28 T145 + G29.2 S1 so Z-homing is ALWAYS accurate
    # even if the user leaves 'Bed Leveling' checked in Bambu Studio's print dialog!
    g, ok_both = _remove_section(
        start_gcode,
        r";=====\s*bed leveling\s*=+",
        r";=====\s*home after wipe mouth end\s*=+",
        (
            "; (Preset) Skipped ABL G29 - unconditional high-precision home + stored mesh\n"
            f"{bed_wait_prefix}"
            "M1002 gcode_claim_action : 13\n"
            "G28 T145\n"
            "G29.2 S1\n"
        ),
    )
    if ok_both:
        return g, ["Wyłączono skanowanie stołu G29, wymuszono pewne bazowanie G28 T145 + zapisaną siatkę G29.2 S1"]
    g, ok = _remove_section(
        start_gcode,
        r";=====\s*bed leveling\s*=+",
        r";=====\s*bed leveling end\s*=+",
        f"; (Preset) Skipped ABL G29 - using stored mesh G29.2 S1\n{bed_wait_prefix}G28 T145\nG29.2 S1",
    )
    if ok:
        return g, ["Wyłączono skanowanie stołu G29 (używa G28 T145 + zapisanej siatki G29.2 S1)"]
    return start_gcode, ["Nie znaleziono sekcji poziomowania stołu (bed leveling)"]


def _apply_parallel_preheat(start_gcode: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    g, n1 = re.subn(r"^\s*M109 S100 H170\b.*$", "; (Preset) Skipped cool-wait M109 S100", start_gcode, flags=re.M)
    if n1:
        notes.append("Usunięto czekanie na schłodzenie dyszy (M109 S100 H170)")
    # Match both older (`gcode_claim_action : 2`) and Bambu Studio 2026 (`gcode_claim_action:54`) headers!
    g, n2 = re.subn(
        r"(;=====\s*wait heatbed\s*=+[\r\n]+M1002 gcode_claim_action\s*:\s*\d+[\r\n]+)M104 S0",
        r"\1M104 S140 ; (Preset) keep nozzle prewarmed at 140C while bed heats",
        g,
    )
    if n2:
        notes.append("Utrzymano dyszę na 140°C podczas dogrzewania stołu (zamiast M104 S0)")
    if not notes:
        notes.append("Brak standardowych bloków grzania sekwencyjnego do przyspieszenia")
    return g, notes


def _force_m1002_flag(start_gcode: str, flag_name: str) -> Tuple[str, int]:
    """Uncomment `;M1002 set_flag <flag>=1` or inject it before `M1002 judge_flag <flag>` (full-size A1)."""
    g, n = re.subn(rf";\s*M1002 set_flag {flag_name}=1", f"M1002 set_flag {flag_name}=1", start_gcode)
    if n:
        return g, n
    if re.search(rf"^\s*M1002\s+set_flag\s+{flag_name}=1\b", g, flags=re.M):
        return g, 1
    g2, n2 = re.subn(
        rf"^(\s*M1002\s+judge_flag\s+{flag_name}\b)",
        rf"M1002 set_flag {flag_name}=1\n\1",
        g,
        count=1,
        flags=re.M,
    )
    return g2, n2


def _remove_balanced_m622_blocks(text: str, start_re: re.Pattern, replacement: str) -> Tuple[str, int]:
    """Remove blocks starting at `start_re` through the matching outer `M623`, supporting nested M622/M623."""
    out_parts: List[str] = []
    pos = 0
    count = 0
    line_re = re.compile(r"[^\n]*(?:\n|$)")
    while True:
        m = start_re.search(text, pos)
        if not m:
            break
        scan = m.start()
        depth = 0
        seen_open = False
        end_idx: Optional[int] = None
        while scan < len(text):
            lm = line_re.match(text, scan)
            if not lm or lm.end() == scan:
                break
            raw_ln = lm.group(0)
            scan = lm.end()
            stripped = raw_ln.strip()
            if scan > m.end() and stripped.startswith(";"):
                c_up = stripped[1:].lstrip().upper()
                if c_up.startswith(("CHANGE_LAYER", "LAYER_CHANGE")):
                    break
            code = stripped.split(";", 1)[0].strip()
            if re.match(r"^M622\s+[JS]\d+", code):
                depth += 1
                seen_open = True
            elif re.match(r"^M623\b", code):
                if seen_open:
                    depth -= 1
                    if depth <= 0:
                        end_idx = scan
                        break
                else:
                    # Legacy pre-2025 flat block (e.g. M622.1 S1 ... M623 without inner M622 J1)
                    end_idx = scan
                    break
        if end_idx is None:
            out_parts.append(text[pos : m.end()])
            pos = m.end()
            continue
        out_parts.append(text[pos : m.start()])
        out_parts.append(replacement)
        pos = end_idx
        count += 1
    out_parts.append(text[pos:])
    return "".join(out_parts), count


def _apply_force_full_calibration(start_gcode: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    g, n1 = _force_m1002_flag(start_gcode, "g29_before_print_flag")
    if n1:
        notes.append("Wymuszono pełny ABL (g29_before_print_flag=1)")
    g, n2 = _force_m1002_flag(g, "extrude_cali_flag")
    if n2:
        notes.append("Wymuszono kalibrację przepływu (extrude_cali_flag=1)")
    if not notes:
        notes.append("Nie znaleziono flag kalibracyjnych w start G-code")
    return g, notes


def _apply_z_offset_delta(start_gcode: str, delta: float) -> Tuple[str, List[str]]:
    # Try modifying existing G29.1 Z{val} or G29.1 Zval
    def _shift(m: re.Match) -> str:
        cur = float(m.group(1))
        new_val = round(cur + delta, 3)
        return f"G29.1 Z{{{new_val:+.3f}}}".replace("+", "") if "{" in m.group(0) else f"G29.1 Z{new_val:.3f}"

    g, n = re.subn(r"G29\.1 Z\{?([+-]?\d+(?:\.\d+)?)\}?", _shift, start_gcode)
    if n:
        return g, [f"Skorygowano istniejący G29.1 Z o {delta:+.2f} mm ({n}x)"]
    addition = f"\n; (Preset) Z-Offset adjustment\nG29.1 Z{delta:.3f}\n"
    return start_gcode + addition, [f"Dodano G29.1 Z{delta:+.2f} mm na końcu start G-code"]


def _apply_disable_tangle(start_gcode: str) -> Tuple[str, List[str]]:
    g, n = re.subn(r"\bM620\.3 W1\b", "M620.3 W0 ; (Preset) tangle detect off", start_gcode)
    if n:
        return g, ["Wyłączono wykrywanie splątania filamentu (M620.3 W0)"]
    return start_gcode + "\nM620.3 W0 ; (Preset) tangle detect off\n", ["Dodano M620.3 W0"]


def _apply_disable_plate_detect(start_gcode: str) -> Tuple[str, List[str]]:
    # Match both commented `; build plate detect ... M623` (A1 mini) and `M1002 judge_flag build_plate_detect_flag ... M623` (full A1 & A1 mini 2026)
    g, ok = _remove_section(
        start_gcode,
        r"(?:;\s*build plate detect[^\r\n]*\r?\n)?M1002\s+judge_flag\s+build_plate_detect_flag",
        r"M623",
        "; (Preset) Build plate detection skipped",
    )
    if ok:
        return g, ["Wyłączono wykrywanie płyty roboczej (G39.4)"]
    g, ok2 = _remove_section(
        start_gcode,
        r";\s*build plate detect",
        r"M623",
        "; (Preset) Build plate detection skipped",
    )
    if ok2:
        return g, ["Wyłączono wykrywanie płyty roboczej (G39.4)"]
    return start_gcode, ["Nie znaleziono bloku wykrywania płyty roboczej"]


def _apply_disable_logo_lamp(start_gcode: str) -> Tuple[str, List[str]]:
    g, n = re.subn(r"\bM960 S5 P1\b", "M960 S5 P0 ; (Preset) logo lamp off", start_gcode)
    if n:
        return g, ["Wyłączono lampkę / logo głowicy (M960 S5 P0)"]
    return start_gcode + "\nM960 S5 P0 ; (Preset) logo lamp off\n", ["Dodano M960 S5 P0"]


def _apply_disable_pei_z_offset(start_gcode: str) -> Tuple[str, List[str]]:
    g, n = re.subn(r"^\s*G29\.1 Z\{?-0\.02\}?.*$", "; (Preset) Textured PEI -0.02 Z-offset disabled", start_gcode, flags=re.M)
    if n:
        return g, ["Wyłączono automatyczny Z-offset -0.02 mm dla Textured PEI"]
    return start_gcode, ["Nie znaleziono G29.1 Z-0.02"]


def _apply_disable_motor_noise_cancel(start_gcode: str) -> Tuple[str, List[str]]:
    g, n = re.subn(r"\bM982\.2 S1\b", "M982.2 S0 ; (Preset) cog noise cancel off", start_gcode)
    if n:
        return g, ["Wyłączono redukcję hałasu silników (M982.2 S0)"]
    return start_gcode, ["Nie znaleziono M982.2 S1"]


def _clamp_first_end_z_move(end_gcode: str, base_printer: str = "") -> str:
    """Clamps the factory initial end-of-print Z hop `G1 Z{max_layer_z + 0.4} F900` to the printer's physical Z ceiling
    (e.g. `G1 Z{min(max_layer_z + 0.4, 180.0)} F900` on A1 mini, `256.0` on A1) so full-height prints never exceed Z max."""
    if not end_gcode:
        return end_gcode
    env = _detect_printer_envelope(end_gcode, base_printer)
    max_z = float(env.get("max_z") or 180.0)
    return re.sub(
        r"(G1\s+Z)\{\s*max_layer_z\s*\+\s*0\.4\s*\}(\s+F900\b)",
        rf"\1{{min(max_layer_z + 0.4, {max_z:.1f})}}\2",
        end_gcode,
    )


def _strip_factory_bambu_park_block(end_gcode: str) -> str:
    """Removes the redundant Bambu A1 / A1 mini factory parking block (`M17 Z0.4` -> `G1 Z{max_layer_z + 100.0} F600`
    -> `G1 X-13/-48 Y180 F3600` -> `G1 Z-1 F600`) when Unified Post-Print Cooling handles lifting & parking at the end,
    eliminating the Z yo-yo while preserving parameter resets (`M220 S100`, `M201.2 K1.0`, `M73.2 R1.0`, `M1002 set_gcode_claim_speed_level : 0`)."""
    if not end_gcode or "M17 Z0.4" not in end_gcode:
        return end_gcode
    pattern = re.compile(
        r"(?:^[ \t]*M400[^\n]*\r?\n)?"
        r"(?:^[ \t]*M17\s+S[^\n]*\r?\n)?"
        r"^[ \t]*M17\s+Z0\.4[^\n]*\r?\n"
        r"[\s\S]*?"
        r"^[ \t]*M17\s+R[^\n]*\r?\n"
        r"(?:[ \t]*\r?\n)*"
        r"(?:^[ \t]*G90[^\n]*\r?\n)?"
        r"^[ \t]*G1\s+X-(?:13(?:\.0)?|48(?:\.2)?)\s+Y(?:180|256)(?:\.0)?\s+F\d+[^\n]*\r?\n"
        r"(?:(?:[ \t]*\r?\n)*^[ \t]*G91[^\n]*\r?\n^[ \t]*G1\s+Z-1(?:\.0)?\s+F\d+[^\n]*\r?\n(?:^[ \t]*G90[^\n]*\r?\n)?(?:^[ \t]*M83[^\n]*\r?\n)?)?",
        flags=re.M,
    )
    cleaned, n = pattern.subn("; (Preset) Removed factory yo-yo park block (handled once after cooling)\n", end_gcode, count=1)
    return cleaned if n else end_gcode


def _deduplicate_consecutive_heater_off(end_gcode: str) -> str:
    """Removes directly consecutive duplicate `M104 S0` or `M140 S0` lines (including when separated only by blank lines)."""
    if not end_gcode:
        return end_gcode
    lines = end_gcode.splitlines()
    out: List[str] = []
    last_cmd: Optional[str] = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            out.append(line)
            continue
        code_only = stripped.split(";", 1)[0].strip().upper()
        if code_only in ("M104 S0", "M140 S0"):
            if last_cmd == code_only:
                continue
            last_cmd = code_only
            out.append(line)
            continue
        if stripped.startswith(";"):
            out.append(line)
            continue
        last_cmd = None
        out.append(line)
    suffix = "\n" if end_gcode.endswith("\n") else ""
    return "\n".join(out) + suffix


def _sanitize_end_gcode(end_gcode: str, base_printer: str = "") -> str:
    g = _clamp_first_end_z_move(end_gcode, base_printer=base_printer)
    g = _deduplicate_consecutive_heater_off(g)
    return g


def _apply_disable_ams_unload_end(end_gcode: str) -> Tuple[str, List[str]]:
    g, ok = _remove_section(
        end_gcode,
        r";\s*pull back filament to AMS",
        r"M621 S255",
        "; (Preset) Kept filament loaded in toolhead (skipped AMS retract)",
    )
    if not ok:
        g, ok = _remove_section(
            end_gcode,
            r"^\s*M620\s+S255\b",
            r"M621 S255",
            "; (Preset) Kept filament loaded in toolhead (skipped AMS retract)",
        )
    if ok:
        return _deduplicate_consecutive_heater_off(g), [
            "Wyłączono cofanie filamentu do AMS na końcu druku (filament zostaje w głowicy!)"
        ]
    return end_gcode, ["Nie znaleziono sekcji cofania filamentu (M620 S255)"]


def _apply_disable_clump_detect(timelapse_gcode: str) -> Tuple[str, List[str]]:
    has_skippable = "; SKIPPABLE_END" in timelapse_gcode
    repl = "; SKIPPABLE_END\n{endif}\n; (Preset) Nozzle clump detection disabled" if has_skippable else "{endif}\n; (Preset) Nozzle clump detection disabled"
    g, ok = _remove_section(
        timelapse_gcode,
        r"(?:;\s*SKIPTYPE:\s*head_wrap_detect\s*[\r\n]+)?M622\.1 S1\s*[\r\n]+M1002 judge_flag g39_(?:3rd_layer_detect|detection)_flag",
        r"M623\s*[\r\n]+(?:;\s*SKIPPABLE_END\s*[\r\n]+)?\{endif\}",
        repl,
    )
    if ok:
        return g, ["Wyłączono okresowe sprawdzanie zatorów dyszy (G39 / G39.3)"]
    return timelapse_gcode, ["Nie znaleziono sekcji sprawdzania zatorów (lub timelapse jest już pusty)"]


def _apply_daily_driver_start(start_gcode: str, is_raw_gcode: bool = False, base_printer: str = "") -> Tuple[str, List[str]]:
    all_notes: List[str] = []
    g, n = _apply_turbo_start_ams(start_gcode)
    all_notes.extend(n)
    g, n = _apply_parallel_preheat(g)
    all_notes.extend(n)
    g, n = _apply_short_prime_line(g, is_raw_gcode=is_raw_gcode, base_printer=base_printer)
    all_notes.extend(n)
    return g, all_notes


def _apply_keep_bed_warm(end_gcode: str, temp: int = 55) -> Tuple[str, List[str]]:
    g, n = re.subn(r"\bM140 S0\b", f"M140 S{temp} ; (Preset) keep bed warm", end_gcode)
    if n:
        return g, [f"Zamieniono M140 S0 na M140 S{temp} (ciepły stół)"]
    return end_gcode + f"\nM140 S{temp} ; (Preset) keep bed warm\n", [f"Dodano M140 S{temp}"]


def _apply_present_print(end_gcode: str, base_printer: str = "") -> Tuple[str, List[str]]:
    if "; (Preset) Present print" in end_gcode:
        return end_gcode, ["Prezentacja stołu była już skonfigurowana (pominięto duplikat)"]
    env = _detect_printer_envelope(end_gcode, base_printer)
    park_x = env["park_x"]
    park_y = env["park_y"]
    # Move X off-bed FIRST before sliding Y forward so it stays clear of the print!
    snippet = (
        "\n; (Preset) Present print\n"
        "G90\n"
        f"G1 X{park_x:g} F6000 ; clear toolhead off bed side first\n"
        f"G1 X{park_x:g} Y{park_y:g} F6000 ; present bed forward safely\n"
    )
    if re.search(r"^\s*M18\b", end_gcode, flags=re.M):
        g = re.sub(r"(?=^\s*M18\b)", snippet, end_gcode, count=1, flags=re.M)
    else:
        g = end_gcode + snippet
    return g, [f"Dodano wysunięcie stołu na Y{park_y:g} z bezpiecznym parkowaniem X{park_x:g} (prezentacja wydruku)"]


def _apply_auto_eject(
    end_gcode: str,
    is_raw_gcode: bool = False,
    base_printer: str = "",
    skip_cooldown: bool = False,
    prior_cool_sec: int = 0,
    raw_max_z: Optional[float] = None,
    raw_eject_meta: Optional[Dict[str, Any]] = None,
    filament_types: Optional[List[str]] = None,
) -> Tuple[str, List[str]]:
    """
    Soft-torque Auto-Eject ('try gently, stall safely if stuck'):
    - Strictly blocked on CoreXY (P1/X1/H2D) where M17 Y0.3 would skew A/B gantry!
    - Uses printer envelope (A1 mini 180mm / A1 256mm) so A1 never descends into center of bed!
    - Material & plate guard: Textured PEI Plate + all-extruder PLA only (never rams PETG/TPU/SuperTack!).
    - Thermal safety: guarantees >= 420s (7 min) total active cooldown (tops up shorter prior cooling!).
    - Triple collision guard: max_layer_z < 120mm, not 'by object', AND back of plate clear (>=30mm behind model).
    - Drops Y-motor current to 30% (M17 S / M17 Y0.3) and pushes gently (F1200 = 20mm/s): loose PLA slides off,
      stuck prints stall the Y motor softly instead of bending the nozzle/hotend!
    - Lifts Z FIRST above model (max_layer_z + 20mm), restores motor current (M17 R), re-homes Y (G28 Y), and parks.
    - Injected BEFORE the finish melody so the printer does not chime 'finished' before pushing!
    """
    if "; (Preset) Soft-Torque Auto-Eject" in end_gcode:
        return end_gcode, ["Soft-Torque Auto-Eject był już obecny (pominięto duplikat)"]

    env = _detect_printer_envelope(end_gcode, base_printer)
    if env.get("is_corexy"):
        return end_gcode, ["Pominięto Auto-Eject: funkcja jest przeznaczona wyłącznie dla drukarek bedslinger (A1 / A1 mini), a nie CoreXY (P1/X1/H2D)!"]

    if not is_raw_gcode and filament_types:
        clean_fils = [str(f).strip().upper() for f in filament_types if str(f).strip()]
        if clean_fils and any(f != "PLA" for f in clean_fils):
            return end_gcode, [
                f"Pominięto Auto-Eject: wykryto materiał poza PLA ({', '.join(clean_fils)}) — blokada kolizyjna dla PETG/TPU/ABS!"
            ]

    max_z = env["max_z"]
    bed_min = env["bed_min"]
    bed_max_x = env.get("bed_max_x", env["bed_max"])
    bed_max_y = env.get("bed_max_y", env["bed_max"])
    back_safe_y = bed_max_y - 30.0  # 135mm on A1 mini, 211mm on A1 -> ensures clear space behind print before descending!
    park_x = env["park_x"]
    park_y = env["park_y"]

    # Thermal safety: NEVER allow skip_cooldown with prior_cool_sec == 0 to drop cooldown!
    # Minimum >= 420s total active cooldown must ALWAYS be emitted before ramming/pushing.
    eff_prior = max(0, int(prior_cool_sec or 0)) if not skip_cooldown else max(0, int(prior_cool_sec or 0))
    rem_cool = max(0, 420 - eff_prior)
    if rem_cool > 0:
        cool_lines = (
            "M106 P1 S255 ; cooling fan 100pct\n"
            f"G4 S{rem_cool} ; active cooldown ({rem_cool}s, total >=7 min -> ~32C on bed without M190 R HMS error)\n"
            "M106 P1 S0\n"
        )
    else:
        cool_lines = ""

    if is_raw_gcode:
        if raw_max_z is None or raw_max_z >= 120.0:
            return end_gcode, [
                "Pominięto Auto-Eject w surowym .gcode: brak bezpiecznej wysokości modelu (<120 mm) lub tryb 'by object'!"
            ]
        meta = raw_eject_meta if isinstance(raw_eject_meta, dict) else _extract_safe_raw_eject_meta(end_gcode)
        raw_max_y = meta.get("max_y")
        raw_bed = str(meta.get("bed_type") or "").strip()
        raw_fils = [str(f).strip().upper() for f in (meta.get("filament_types") or []) if str(f).strip()]
        if raw_bed != "Textured PEI Plate":
            return end_gcode, [
                f"Pominięto Auto-Eject w surowym .gcode: wymagana płyta 'Textured PEI Plate' (wykryto: '{raw_bed or 'nieznana'}')!"
            ]
        if not raw_fils or any(f != "PLA" for f in raw_fils):
            return end_gcode, [
                f"Pominięto Auto-Eject w surowym .gcode: dozwolony wyłącznie materiał PLA (wykryto: '{', '.join(raw_fils) or 'nieznany'}')!"
            ]
        if raw_max_y is None or float(raw_max_y) > back_safe_y:
            return end_gcode, [
                f"Pominięto Auto-Eject w surowym .gcode: brak bezpiecznego luzu za wydrukiem (max_y={raw_max_y}, limit<={back_safe_y:.1f} mm)!"
            ]
        z_lift1 = min(raw_max_z + 15.0, max_z)
        z_lift2 = min(raw_max_z + 20.0, max_z)
        eject = (
            "\n; (Preset) Soft-Torque Auto-Eject (M17 Y0.3 safety fuse + G28 Y recovery, NO M190 R!)\n"
            "M400\n"
            "M104 S0 ; hotend off\n"
            "M140 S0 ; bed off\n"
            f"{cool_lines}"
            "G90\n"
            f"G1 Z{z_lift1:.1f} F1200 ; lift Z FIRST above model (clamped to {max_z:.1f}mm)\n"
            f"G1 X{env['center_x']:g} Y{bed_max_y:g} F6000 ; safe behind model (away from back steel tab)\n"
            "M17 S ; save factory motor currents\n"
            "M17 Y0.3 ; soft-torque Y fuse (30pct power — stalls gently if print is still stuck!)\n"
            "G1 Z4 F600 ; push height (4mm above PEI, clears brims)\n"
            "G1 Y5 F1200 ; slow gentle push (20mm/s) off front edge\n"
            "M400\n"
            f"G1 Z{z_lift2:.1f} F1200 ; lift Z FIRST above model BEFORE restoring/homing Y!\n"
            "M17 R ; restore full motor currents\n"
            "G28 Y ; re-home Y safely in case soft-torque Y skipped steps\n"
            f"G1 X{park_x:g} Y{park_y:g} F6000 ; clean park\n"
        )
    else:
        eject = (
            "\n; (Preset) Soft-Torque Auto-Eject (M17 Y0.3 fuse + all-extruder PLA/Textured PEI blocks PETG/TPU + back-clearance guard + G28 Y recovery, NO M190 R!)\n"
            f"{{if max_layer_z < 120.0 && print_sequence != \"by object\" && curr_bed_type == \"Textured PEI Plate\" && filament_type[initial_no_support_extruder] == \"PLA\" && filament_type[initial_extruder] == \"PLA\" && (first_layer_print_min[1] + first_layer_print_size[1]) <= {back_safe_y:.1f}}}\n"
            "M400\n"
            "M104 S0 ; hotend off\n"
            "M140 S0 ; bed off\n"
            f"{cool_lines}"
            "G90\n"
            f"G1 Z{{min(max_layer_z + 15.0, {max_z:.1f})}} F1200 ; lift Z FIRST before moving XY\n"
            f"G1 X{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_center_no_wipe_tower[0]))}} Y{bed_max_y:g} F6000 ; align behind actual model X center\n"
            "M17 S ; save factory motor currents\n"
            "M17 Y0.3 ; soft-torque Y fuse (30pct power — stalls gently if print is still stuck!)\n"
            "G1 Z4 F600 ; push height (4mm above PEI, clears brims)\n"
            "G1 Y5 F1200 ; slow gentle push (20mm/s) off front edge\n"
            "M400\n"
            f"G1 Z{{min(max_layer_z + 20.0, {max_z:.1f})}} F1200 ; lift Z FIRST above model BEFORE restoring/homing Y!\n"
            "M17 R ; restore full motor currents\n"
            "G28 Y ; re-home Y safely in case soft-torque Y skipped steps on resistance\n"
            f"G1 X{park_x:g} Y{park_y:g} F6000 ; clean park\n"
            "{endif}\n"
        )
    g = _inject_before_finish_sound_or_m18(end_gcode, eject)
    return g, ["Dodano miękki Auto-Eject (bezpiecznik M17 Y0.3 + strażnik PLA/Textured PEI + blokada tyłu stołu + G28 Y)"]


def _apply_anti_ooze_clean_tip(
    end_gcode: str,
    is_raw_gcode: bool = False,
    base_printer: str = "",
    raw_max_z: Optional[float] = None,
    raw_by_object: bool = False,
) -> Tuple[str, List[str]]:
    """
    3-Stage Anti-Ooze Clean Tip (eliminates hanging string WITHOUT clogging the heatbreak or breaking AMS cut!):
    1) Crisp -1.8 mm snap-retract right after G92 E0 (matches any Bambu Studio E-0.4..0.9 F* retract).
    2) On A1 / A1 mini: at printer's exact wiper_park (X-13.5 on A1 mini, X-48.2 on A1) RIGHT BEFORE
       M620 S255 cuts the filament (with by-object Z-ceiling lift first!), pulls -3.0 mm slowly (F600)
       to relieve nozzle pressure (-4.8 mm total with Stage 1 — stays 100% inside the 8-10 mm meltzone so
       zero heat-creep/bulb clog risk even on PLA Silk, Matte, CF or when stacked with slicer cut-retract!).
       On CoreXY (P1/X1/H2D): skips negative-X A1 chute moves (only performs Stage 1 snap-retract).
    3) Right AFTER M621 S255 (or before factory M104 S0 when AMS unload is disabled — adding a safe -3.0 mm
       pressure-relief pull over the chute first, -4.8 mm total), turns the hotend heater OFF immediately
       (`M104 S0` — NO slow blocking `M109 S140` cooldown wait!), runs a crisp 6-second 100% fan tip-freeze
       blast (`M106 P1 S255` -> `M400 P6000` -> `M106 P1 S0`), and executes Bambu's F3000-latch / F30000-snap
       purge wiper sequence guarded against tall (`max_layer_z > max_z - 5.0`) and `by object` prints.
    """
    if "; (Preset) Anti-Ooze Clean Tip" in end_gcode:
        return end_gcode, ["Anty-nitka Anti-Ooze Clean Tip był już obecny (pominięto duplikat)"]

    g = end_gcode
    notes: List[str] = []

    # Detect printer envelope BEFORE mutating g so CoreXY is NEVER misclassified as A1 mini!
    env = _detect_printer_envelope(g, base_printer)
    max_z = env["max_z"]
    safe_ceiling = max_z - 5.0
    wiper_park = env["wiper_park"]
    wiper_snap = env["wiper_snap"]
    is_corexy = bool(env.get("is_corexy"))

    # Stage 1: Crisp snap-retract before first Z-lift (matches Bambu Studio 2024-2026 F1800/F2400/F300 variants)
    new_g, n1 = re.subn(
        r"G1\s+E-0\.[4-9]\s+F\d+[^\n]*",
        "G1 E-1.8 F3600 ; (Anti-Ooze 1/3) crisp snap-retract before lift",
        g,
        count=1,
    )
    if n1:
        g = new_g
        notes.append("Szybka retrakcja -1.8 mm przed podniesieniem z modelu")
    else:
        new_g2, n2 = re.subn(
            r"(^\s*G92\s+E0[^\n]*$)",
            r"\1\nG1 E-1.8 F3600 ; (Anti-Ooze 1/3) crisp snap-retract before lift",
            g,
            count=1,
            flags=re.M,
        )
        if n2:
            g = new_g2
            notes.append("Dodano szybką retrakcję -1.8 mm po G92 E0")

    if is_corexy:
        notes.append("Drukarka CoreXY (P1/X1/H2D): zastosowano retrakcję -1.8 mm (pominięto ujemne ruchy X wycieraczki A1)")
        return g, notes

    # Stage 2: Safe meltzone pressure relief (-3.0 mm @ F600, -4.8 mm total) at exact wiper_park RIGHT BEFORE M620 S255 cuts!
    raw_must_guard = bool(raw_by_object or raw_max_z is None or raw_max_z > safe_ceiling)
    if is_raw_gcode:
        if raw_must_guard:
            pre_cut_z_guard = (
                f"G1 Z{max_z:g} F1200 ; lift Z FIRST to full ceiling (tall/unknown/by-object raw gcode guard before wiper move)\n"
            )
        else:
            pre_cut_z_guard = ""
    else:
        pre_cut_z_guard = (
            f"{{if print_sequence == \"by object\" || max_layer_z > {safe_ceiling:.1f}}}\n"
            f"G1 Z{max_z:g} F1200 ; lift Z FIRST to full ceiling in tall/by-object mode before moving X to wiper\n"
            "{endif}\n"
        )
    evac_before_cut = (
        f"; (Anti-Ooze 2/3) safe pressure relief (-3.0mm @ F600, -4.8mm total) at X{wiper_park:g} BEFORE cutter slices filament!\n"
        "G90\n"
        f"{pre_cut_z_guard}"
        f"G1 X{wiper_park:g} F3000 ; ensure over purge chute off the bed\n"
        "M83\n"
        "G1 E-3.0 F600 ; safe meltzone pressure-relief pull (-4.8mm total — stays inside meltzone, zero heatbreak clog risk!)\n"
        "G90\n"
        "M400\n"
    )
    m_pre_cut = re.search(r"^\s*M620\s+S255[^\n]*$", g, flags=re.M)
    has_ams_unload = m_pre_cut is not None
    if m_pre_cut:
        g = g[:m_pre_cut.start()] + evac_before_cut + g[m_pre_cut.start():]
        notes.append(f"Bezpieczna retrakcja -3 mm @ F600 nad zsypem X{wiper_park:g} (łącznie -4.8 mm) tuż PRZED obcięciem M620/T255")

    # Stage 3: Immediate heater OFF (M104 S0) + crisp 6s tip-freeze blast + collision-guarded Bambu F3000/F18000 wiper snap
    if is_raw_gcode:
        if raw_must_guard:
            z_lift_snippet = (
                f"G1 Z{max_z:g} F1200 ; lift Z FIRST to full ceiling (tall/unknown/by-object raw gcode 100pct collision-safe!)\n"
                f"G1 X{wiper_park:g} F3000 ; stay parked off-bed over purge chute\n"
            )
            wiper_snap_snippet = ""
        else:
            safe_raw_z = min(float(raw_max_z) + 3.0, max_z)  # type: ignore[arg-type]
            z_lift_snippet = (
                f"G1 Z{safe_raw_z:.1f} F1200 ; lift +3mm above measured max Z (clamped to {max_z:g}mm ceiling)\n"
                f"G1 X{wiper_park:g} F3000 ; stay off-bed over purge chute\n"
            )
            wiper_snap_snippet = (
                f"G1 X{wiper_snap:g} F18000 ; controlled wiper snap 1\n"
                f"G1 X{wiper_park:g} F3000 ; latch paddle\n"
                f"G1 X{wiper_snap:g} F18000 ; controlled wiper snap 2\n"
                f"G1 X{wiper_park:g} F3000 ; latch paddle\n"
                f"G1 X{wiper_snap:g} F18000 ; wiper snap 3\n"
                f"G1 X{wiper_park:g} F3000 ; park over chute\n"
            )
    else:
        z_lift_snippet = (
            f"{{if print_sequence == \"by object\" || max_layer_z > {safe_ceiling:.1f}}}\n"
            f"G1 Z{max_z:g} F1200 ; lift Z FIRST to full ceiling (tall/by-object 100pct collision-safe!)\n"
            f"G1 X{wiper_park:g} F3000 ; stay parked off-bed over purge chute\n"
            "{else}\n"
            f"G1 Z{{min(max_layer_z + 3.0, {max_z:.1f})}} F1200 ; lift +3mm above highest layer FIRST\n"
            f"G1 X{wiper_park:g} F3000 ; latch purge wiper paddle gently (Bambu F3000 speed)\n"
            "{endif}\n"
        )
        wiper_snap_snippet = (
            f"{{if max_layer_z <= {safe_ceiling:.1f} && print_sequence != \"by object\"}}\n"
            f"G1 X{wiper_snap:g} F18000 ; controlled wiper snap 1\n"
            f"G1 X{wiper_park:g} F3000 ; latch paddle\n"
            f"G1 X{wiper_snap:g} F18000 ; controlled wiper snap 2\n"
            f"G1 X{wiper_park:g} F3000 ; latch paddle\n"
            f"G1 X{wiper_snap:g} F18000 ; wiper snap 3\n"
            f"G1 X{wiper_park:g} F3000 ; park over chute\n"
            "{endif}\n"
        )
    no_ams_hot_retract = (
        ""
        if has_ams_unload
        else (
            "M83\n"
            "G1 E-3.0 F600 ; (Anti-Ooze no-AMS-unload) safe -3mm pressure-relief pull (-4.8mm total, zero heatbreak clog)\n"
            "M400\n"
        )
    )
    wipe_block = (
        "\n; (Preset) Anti-Ooze Clean Tip 3/3 (fast M104 S0 + 6s tip-freeze blast & collision-guarded F3000/F18000 wiper snap)\n"
        "G90\n"
        f"{z_lift_snippet}"
        f"{no_ams_hot_retract}"
        "M104 S0 ; nozzle heater completely off immediately (fast tip-freeze, zero blocking wait!)\n"
        "M106 P1 S255 ; brief 6s tip-freeze blast over purge chute\n"
        "M400 P6000 ; short 6s skin-freeze (Bambu native M400 P6000 — prevents hanging string without 60-100s fan roar)\n"
        "M106 P1 S0 ; part fan off immediately\n"
        "M400 P200 ; brief settle\n"
        f"{wiper_snap_snippet}"
        "M400\n"
    )
    m_ams = re.search(r"^\s*M621\s+S255[^\n]*$", g, flags=re.M)
    if m_ams:
        pos = m_ams.end()
        g = g[:pos] + wipe_block + g[pos:]
        notes.append("Natychmiastowe wyłączenie grzałki (M104 S0), krótki 6 s przedmuch (M400 P6000) i 3× strzał wycieraczki (F3000/F18000, z blokadą dla wysokich modeli)")
    else:
        m_m104 = re.search(r"^\s*M104\s+S0[^\n]*$", g, flags=re.M)
        if m_m104:
            g = g[:m_m104.start()] + wipe_block + g[m_m104.start():]
        else:
            g = _inject_before_finish_sound_or_m18(g, wipe_block)
        notes.append("Bezpieczna retrakcja -3 mm nad zsypem (łącznie -4.8 mm), szybki 6 s przedmuch (M104 S0 + M400 P6000) i 3× strzał wycieraczki")
    g = _sanitize_end_gcode(g, base_printer=base_printer)
    return g, notes


def _detect_printer_envelope(end_gcode: str, base_printer: str = "") -> Dict[str, Any]:
    """
    Detects physical printer build envelope & safe park/wiper coordinates so cooling/park/anti-ooze
    moves NEVER drive a 256mm/325mm CoreXY gantry down to Z180 or emit negative-X bed-slinger moves on CoreXY!
    """
    bp = (base_printer or "").lower().strip()
    eg = end_gcode or ""
    # 0. Bambu Lab H2D / H2D Laser (350x320x325 mm asymmetric CoreXY) — MUST precede generic 250mm CoreXY!
    if "h2" in bp:
        return {
            "is_corexy": True,
            "has_aux_fan": True,
            "has_chamber_fan": True,
            "unknown_printer": False,
            "max_z": 325.0,
            "bed_min": 15.0,
            "bed_max": 305.0,
            "bed_max_x": 335.0,
            "bed_max_y": 305.0,
            "center_x": 175.0,
            "center_y": 160.0,
            "park_x": 175.0,
            "park_y": 322.0,
            "wiper_park": 175.0,
            "wiper_snap": 210.0,
        }
    # 1. Bambu Lab P1P (256x256x250 mm open-frame CoreXY: NO aux P2 or chamber P3 fan!)
    if "p1p" in bp:
        return {
            "is_corexy": True,
            "has_aux_fan": False,
            "has_chamber_fan": False,
            "unknown_printer": False,
            "max_z": 250.0,
            "bed_min": 15.0,
            "bed_max": 241.0,
            "bed_max_x": 241.0,
            "bed_max_y": 241.0,
            "center_x": 128.0,
            "center_y": 128.0,
            "park_x": 128.0,
            "park_y": 250.0,
            "wiper_park": 65.0,
            "wiper_snap": 100.0,
        }
    # 2. Bambu Lab CoreXY (P1S/X1/X1C/X1E/P2 256x256x250, parks at X128 Y250)
    is_corexy = (
        any(k in bp for k in ("x1", "p1", "p2"))
        or (not bp and ("G1 Z250" in eg or "G1 X128 Y250" in eg) and "G1 X-13" not in eg and "G1 X-48" not in eg)
    )
    if is_corexy:
        return {
            "is_corexy": True,
            "has_aux_fan": True,
            "has_chamber_fan": True,
            "unknown_printer": False,
            "max_z": 250.0,
            "bed_min": 15.0,
            "bed_max": 241.0,
            "bed_max_x": 241.0,
            "bed_max_y": 241.0,
            "center_x": 128.0,
            "center_y": 128.0,
            "park_x": 128.0,
            "park_y": 250.0,
            "wiper_park": 65.0,
            "wiper_snap": 100.0,
        }
    # 3. Bambu Lab A1 (full-size 256x256x256, parks at X-48 Y250, wiper at X-48.2 <-> X-28.5)
    is_a1_mini = ("mini" in bp) or ("a1m" in bp)
    is_a1_full = (
        ("a1" in bp and not is_a1_mini)
        or (not bp and ("G1 X-48" in eg or ("G1 Z256" in eg and "G1 X-13" not in eg)))
    )
    if is_a1_full:
        return {
            "is_corexy": False,
            "has_aux_fan": False,
            "has_chamber_fan": False,
            "unknown_printer": False,
            "max_z": 256.0,
            "bed_min": 15.0,
            "bed_max": 241.0,
            "bed_max_x": 241.0,
            "bed_max_y": 241.0,
            "center_x": 128.0,
            "center_y": 128.0,
            "park_x": -48.0,
            "park_y": 250.0,
            "wiper_park": -48.2,
            "wiper_snap": -28.5,
        }
    # 4. Unknown/Custom explicit non-Bambu printer (e.g. "Custom CoreXY 300") — NEVER drop to A1 mini Z180 / X-13!
    if bp and not is_a1_mini:
        m_size = re.search(r"\b(\d{3})\b", bp)
        guess_dim = max(256.0, min(400.0, float(m_size.group(1)))) if m_size else 300.0
        bed_m = max(200.0, guess_dim - 15.0)
        return {
            "is_corexy": True,
            "has_aux_fan": False,
            "has_chamber_fan": False,
            "unknown_printer": True,
            "max_z": guess_dim,
            "bed_min": 15.0,
            "bed_max": bed_m,
            "bed_max_x": bed_m,
            "bed_max_y": bed_m,
            "center_x": round(guess_dim * 0.5, 1),
            "center_y": round(guess_dim * 0.5, 1),
            "park_x": round(guess_dim * 0.5, 1),
            "park_y": min(guess_dim, bed_m + 5.0),
            "wiper_park": 65.0,
            "wiper_snap": 100.0,
        }
    # Default: Bambu Lab A1 mini (180x180x180, parks at X-13 Y180, wiper at X-13.5 <-> X0)
    return {
        "is_corexy": False,
        "has_aux_fan": False,
        "has_chamber_fan": False,
        "unknown_printer": False,
        "max_z": 180.0,
        "bed_min": 15.0,
        "bed_max": 165.0,
        "bed_max_x": 165.0,
        "bed_max_y": 165.0,
        "center_x": 90.0,
        "center_y": 90.0,
        "park_x": -13.0,
        "park_y": 180.0,
        "wiper_park": -13.5,
        "wiper_snap": 0.0,
    }


def _extract_safe_raw_max_z(gcode_text: str) -> Optional[float]:
    """
    Conservatively extracts the true highest printed Z from a sliced .gcode file.
    Returns None (= do NOT fly over bed!) if print_sequence is 'by object' or height cannot be proven.
    """
    # Never fly over a print-by-object plate where an earlier object can be taller than the last one!
    if re.search(r";\s*print_sequence\s*=\s*by object", gcode_text, flags=re.I):
        return None
    idx = gcode_text.rfind("MACHINE_END_GCODE_START")
    body = gcode_text[:idx] if idx != -1 else gcode_text
    max_z: Optional[float] = None
    mz = re.search(r"^;\s*max_z_height:\s*([0-9.]+)", gcode_text[:20000], flags=re.M)
    if mz:
        try:
            max_z = float(mz.group(1))
        except ValueError:
            pass
    # Also scan absolute G0/G1 Z moves in the printed body to ensure max_z is NEVER underestimated
    is_rel = False
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        code = s.split(";", 1)[0].strip()
        if code.startswith("G91"):
            is_rel = True
            continue
        if code.startswith("G90"):
            is_rel = False
            continue
        if not is_rel and (code.startswith("G0 ") or code.startswith("G1 ")):
            m_z = re.search(r"\bZ([0-9]+(?:\.[0-9]+)?)", code)
            if m_z:
                try:
                    zv = float(m_z.group(1))
                    if max_z is None or zv > max_z:
                        max_z = zv
                except ValueError:
                    pass
    return max_z


def _extract_safe_raw_eject_meta(gcode_text: str) -> Dict[str, Any]:
    """Conservatively extract printed max_y, curr_bed_type, and filament_types from raw .gcode."""
    idx = gcode_text.rfind("MACHINE_END_GCODE_START")
    body = gcode_text[:idx] if idx != -1 else gcode_text

    bed_type = ""
    m_bed = re.search(r"^;\s*curr_bed_type\s*=\s*(.+)$", gcode_text, flags=re.M | re.I)
    if m_bed:
        bed_type = m_bed.group(1).strip().strip('"').strip("'")

    filament_types: List[str] = []
    m_fil = re.search(r"^;\s*filament_type\s*=\s*(.+)$", gcode_text, flags=re.M | re.I)
    if m_fil:
        raw_ft = m_fil.group(1).strip()
        for part in re.split(r"[;,]", raw_ft):
            tok = part.strip().strip('"').strip("'")
            if tok:
                filament_types.append(tok.upper())

    max_y: Optional[float] = None
    is_rel = False
    in_layers = False
    saw_layer_marker = False
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith(";"):
            if "LAYER_CHANGE" in s or "CHANGE_LAYER" in s or "layer num/total_layer_" in s:
                in_layers = True
                saw_layer_marker = True
            continue
        code = s.split(";", 1)[0].strip()
        if not code:
            continue
        if code == "G91" or code.startswith(("G91 ", "G91\t")):
            is_rel = True
            continue
        if code == "G90" or code.startswith(("G90 ", "G90\t")):
            is_rel = False
            continue
        if not is_rel and (code.startswith("G0 ") or code.startswith("G1 ")):
            # Count moves inside printed layers (or extruding G1 moves if layer markers are omitted)
            if in_layers or (not saw_layer_marker and "E" in code):
                m_y = re.search(r"\bY(-?[0-9]+(?:\.[0-9]+)?)", code)
                if m_y:
                    try:
                        yv = float(m_y.group(1))
                        if 0.0 <= yv <= 400.0 and (max_y is None or yv > max_y):
                            max_y = yv
                    except ValueError:
                        pass

    return {
        "max_y": max_y,
        "bed_type": bed_type,
        "filament_types": filament_types,
    }


def _inject_before_finish_sound_or_m18(end_gcode: str, snippet: str) -> str:
    """Injects an end-of-print routine BEFORE the finish melody (and M18) so notifications/melody trigger after it completes."""
    if ";=====printer finish" in end_gcode:
        return re.sub(r"(?=;=====printer finish)", snippet, end_gcode, count=1)
    if "; (Preset) Custom melody:" in end_gcode:
        return re.sub(r"(?=; \(Preset\) Custom melody:)", snippet, end_gcode, count=1)
    if re.search(r"^\s*M18\b", end_gcode, flags=re.M):
        return re.sub(r"(?=^\s*M18\b)", snippet, end_gcode, count=1, flags=re.M)
    return end_gcode.rstrip() + "\n" + snippet


def _apply_bed_heat_soak(start_gcode: str, seconds: int = 120) -> Tuple[str, List[str]]:
    """Waits `seconds` after the first bed-temp wait (M190) so the entire plate equalizes thermally."""
    snippet = f"\n; (Preset) Bed Heat Soak ({seconds}s anti-warp)\nM400\nG4 S{seconds}\n"
    m = re.search(r"^\s*M190\b[^\n]*$", start_gcode, flags=re.M)
    if m:
        pos = m.end()
        return start_gcode[:pos] + snippet + start_gcode[pos:], [f"Dodano wygrzewanie stołu Heat Soak ({seconds} s po M190)"]
    return start_gcode.rstrip() + snippet, [f"Dodano wygrzewanie stołu Heat Soak ({seconds} s)"]


def _bed_cool_seconds_for_target(target_temp: int) -> int:
    """
    Calibrated Bambu-safe active-fan cooldown duration on A1 mini 180x180 bed (avoids M190 R HMS error!).
    Hardware-calibrated from real A1 mini measurements (65C -> 48C in 120s -> ~165s for 45C).
    """
    if target_temp <= 35:
        return 420  # 7 min active 100% fan -> ~34-35C
    if target_temp <= 39:
        return 300  # 5 min active 100% fan -> ~38-39C
    if target_temp <= 42:
        return 220  # 3m 40s active 100% fan -> ~41-42C
    return 165      # 2m 45s active 100% fan -> ~44-45C (fixed from 120s which reached 48C)


def _apply_unified_post_cooling(
    end_gcode: str,
    wait_bed_temp: Optional[int] = None,
    turbo_fan_sec: int = 0,
    slow_anneal: bool = False,
    is_raw_gcode: bool = False,
    raw_max_z: Optional[float] = None,
    explicit_cool_sec: Optional[int] = None,
    base_printer: str = "",
) -> Tuple[str, List[str]]:
    """
    Single smooth overhead post-print cooling block — NEVER bounces up/down twice, NEVER uses M190 R,
    and is 100% mathematically collision-guarded across A1 mini (180mm), A1 (256mm), and CoreXY (250mm):
    - Overhead sweep runs up to max_layer_z <= (max_z - 5mm) AND print_sequence != "by object"
      (full +10mm hover up to 170mm A1 mini / 246mm A1, >=5mm headroom up to 175mm / 251mm;
       only prints practically touching Z180/Z256 ceiling where 0-4mm remains cool from the side!).
    - For ceiling-touching prints or Print by Object, lifts Z FIRST to full max_z ceiling BEFORE parking off-bed!
    """
    notes: List[str] = []
    if not wait_bed_temp and turbo_fan_sec <= 0 and not slow_anneal and not explicit_cool_sec:
        return end_gcode, notes
    if "; (Preset) Unified Post-Print Cooling" in end_gcode:
        return end_gcode, ["Chłodzenie końcowe było już skonfigurowane (pominięto duplikat)"]

    env = _detect_printer_envelope(end_gcode, base_printer)
    max_z = env["max_z"]
    safe_ceiling = max_z - 5.0  # 175mm on A1 mini, 251mm on A1 -> guarantees >=5-10mm clearance & prevents 0mm scrape at Z180/Z256!
    bed_min = env["bed_min"]
    bed_max_x = env.get("bed_max_x", env["bed_max"])
    bed_max_y = env.get("bed_max_y", env["bed_max"])
    has_aux = bool(env.get("has_aux_fan"))
    has_chamber = bool(env.get("has_chamber_fan"))
    is_unknown = bool(env.get("unknown_printer"))
    park_x = env["park_x"]
    park_y = env["park_y"]

    if is_raw_gcode:
        if raw_max_z is not None and raw_max_z <= safe_ceiling:
            z_safe = f"{min(raw_max_z + 15.0, max_z):.2f}"
            z_hover = f"{min(raw_max_z + 10.0, max_z):.2f}"
            z_up = f"{min(raw_max_z + 80.0, max_z):.2f}"
            move_in = (
                f"G90\nG1 Z{z_safe} F1200 ; lift Z FIRST (+15mm above model) before any XY move\n"
                f"G1 X{env['center_x']:g} Y{env['center_y']:g} F6000 ; center nozzle & wrap-around cooling duct directly over bed center\n"
                f"G1 Z{z_hover} F1200 ; safe +10mm (1cm) strong airflow above tallest layer\n"
            )
            move_out = (
                f"G1 Z{z_up} F1200 ; lift Z FIRST before parking\n"
                f"G1 X{park_x:g} F6000 ; clear off bed side\n"
                f"G1 X{park_x:g} Y{park_y:g} F6000 ; park head & present print\n"
            )
        else:
            move_in = ""
            move_out = ""
    else:
        # ALWAYS lift Z FIRST (+15mm) before ANY X/Y move (even if user manually deleted factory Z-lift!),
        # clamp X/Y strictly inside [bed_min..bed_max_x / bed_max_y] (clear of plate edges & rear steel alignment tab),
        # and aim nozzle + wrap-around part-cooling duct directly at the print center (zero Y offset!).
        move_in = (
            "G90\n"
            f"G1 Z{{min(max_layer_z + 15.0, {max_z:.1f})}} F1200 ; lift Z FIRST (+15mm) before moving over plate\n"
            f"G1 X{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_center_no_wipe_tower[0]))}} "
            f"Y{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_center_no_wipe_tower[1]))}} F6000 ; center cooling duct directly over print\n"
            f"G1 Z{{min(max_layer_z + 10.0, {max_z:.1f})}} F1200 ; settle safely +10mm (1cm) above tallest model\n"
        )
        move_out = (
            f"G1 Z{{min(max_layer_z + 80.0, {max_z:.1f})}} F1200 ; lift Z FIRST before parking\n"
            f"G1 X{park_x:g} F6000 ; move off bed side first\n"
            f"G1 X{park_x:g} Y{park_y:g} F6000 ; park head & present print\n"
        )

    lines = [
        "\n; (Preset) Unified Post-Print Cooling (collision-guarded, Bambu-safe, NO M190 R!)",
        "M400 ; wait all moves done",
        "M104 S0 ; hotend off",
    ]

    if slow_anneal:
        lines.extend([
            "M106 P1 S0 ; fan off during gentle anti-warp hold",
            "M140 S55 ; gentle 55C anneal hold (no M190 R!)",
            "G4 S120 ; hold 2 min to relieve PETG stress",
            "M140 S0 ; bed heater off",
        ])
        notes.append("Stopniowe wygrzewanie Anti-Warp (55°C przez 2 min bez M190 R)")

    # Determine unified fan-hover cooling duration (explicit_cool_sec overrides default table if provided!)
    cool_sec = 0
    if explicit_cool_sec is not None and explicit_cool_sec > 0:
        cool_sec = int(explicit_cool_sec)
    elif wait_bed_temp is not None:
        cool_sec = max(cool_sec, _bed_cool_seconds_for_target(wait_bed_temp))
    if turbo_fan_sec > 0:
        cool_sec = max(cool_sec, turbo_fan_sec)
    if slow_anneal and cool_sec == 0:
        cool_sec = 180

    if cool_sec > 0:
        lines.append("M140 S0 ; ensure bed heater is off")
        is_corexy = bool(env.get("is_corexy"))
        if is_raw_gcode and not move_in:
            # Tall raw G-code (or unknown Z) — toolhead cannot safely hover over the model!
            lines.append("M106 P1 S0 ; part fan OFF — model too tall for overhead cooling (no useless blowing over wiper)")
            if is_corexy and (has_aux or has_chamber):
                lines.append("; (Preset) MQTT_COOL_COREXY_AUX_ONLY")
                if has_aux:
                    lines.append("M106 P2 S255 ; CoreXY aux bed fan 100pct (P1 stays OFF)")
                if has_chamber:
                    lines.append("M106 P3 S255 ; CoreXY chamber fan 100pct")
                lines.append(f"G4 S{cool_sec} ; safe CoreXY aux+chamber cooldown ({cool_sec}s)")
                if has_aux:
                    lines.append("M106 P2 S0")
                if has_chamber:
                    lines.append("M106 P3 S0")
            else:
                lines.append("; (Preset) MQTT_COOL_PASSIVE_TALL")
            notes.append(
                "Wysoki model: chłodzenie CoreXY wyłącznie Aux P2 + Komora P3 (P1 wyłączony nad wiperem)"
                if (is_corexy and (has_aux or has_chamber))
                else "Wysoki model (brak miejsca nad wydrukiem): ciche chłodzenie pasywne bez P1 nad wiperem"
            )
        else:
            if not is_raw_gcode:
                lines.append(f"{{if max_layer_z <= {safe_ceiling:.1f} && print_sequence != \"by object\"}}")
            if move_in:
                lines.append(move_in.rstrip())
            lines.append("M106 P1 S255 ; part fan 100pct directly above model(s)")
            if has_aux:
                lines.append("M106 P2 S255 ; CoreXY aux fan 100pct")
            if has_chamber:
                lines.append("M106 P3 S255 ; CoreXY chamber fan 100pct")
            if not is_raw_gcode and cool_sec >= 50:
                x_in_min = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.15))}}"
                x_in_max = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.85))}}"
                x_mid = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_center_no_wipe_tower[0]))}}"
                y_in_min = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.15))}}"
                y_in_max = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.85))}}"
                y_mid = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_center_no_wipe_tower[1]))}}"
                ring_loop = [
                    (x_mid, y_in_min),
                    (x_in_max, y_in_min),
                    (x_in_max, y_mid),
                    (x_in_max, y_in_max),
                    (x_mid, y_in_max),
                    (x_in_min, y_in_max),
                    (x_in_min, y_mid),
                    (x_in_min, y_in_min),
                    (x_mid, y_mid),
                ]
                n_passes = max(1, min(4, round(cool_sec / 75.0)))
                all_steps = ring_loop * n_passes
                eff_dwell_budget = max(len(all_steps) * 2, cool_sec - len(all_steps) * 2)
                base_dwell = max(2, eff_dwell_budget // len(all_steps))
                rem_dwell = eff_dwell_budget
                for idx_w, (wx, wy) in enumerate(all_steps):
                    dwell = rem_dwell if idx_w == len(all_steps) - 1 else min(base_dwell, rem_dwell)
                    if dwell <= 0:
                        break
                    lines.append(f"G1 X{wx} Y{wy} F900 ; smooth continuous cooling sweep {idx_w + 1}/{len(all_steps)} (inset ring)")
                    lines.append(f"G4 S{dwell} ; active fan cooldown ({dwell}s, total {cool_sec}s, zero HMS errors)")
                    rem_dwell -= dwell
            elif is_raw_gcode and move_in and cool_sec >= 50:
                cx = float(env["center_x"])
                cy = float(env["center_y"])
                rad = round(min(48.0, (min(bed_max_x, bed_max_y) - bed_min) * 0.32), 1)
                raw_ring = [
                    (cx, max(bed_min, cy - rad)),
                    (min(bed_max_x, cx + rad), cy),
                    (cx, min(bed_max_y, cy + rad)),
                    (max(bed_min, cx - rad), cy),
                    (cx, cy),
                ]
                n_passes = max(1, min(4, round(cool_sec / 65.0)))
                all_raw = raw_ring * n_passes
                eff_dwell = max(len(all_raw) * 2, cool_sec - len(all_raw) * 3)
                base_dw = max(2, eff_dwell // len(all_raw))
                rem_dw = eff_dwell
                for idx_w, (wx, wy) in enumerate(all_raw):
                    dw = rem_dw if idx_w == len(all_raw) - 1 else min(base_dw, rem_dw)
                    if dw <= 0:
                        break
                    lines.append(f"G1 X{wx:.1f} Y{wy:.1f} F900 ; smooth continuous cooling sweep {idx_w + 1}/{len(all_raw)}")
                    lines.append(f"G4 S{dw} ; active fan cooldown ({dw}s, total {cool_sec}s, zero HMS errors)")
                    rem_dw -= dw
            else:
                lines.append(f"G4 S{cool_sec} ; unified active cooldown ({cool_sec}s, zero HMS errors)")
            lines.append("M106 P1 S0 ; part fan off")
            if has_aux:
                lines.append("M106 P2 S0 ; aux fan off")
            if has_chamber:
                lines.append("M106 P3 S0 ; chamber fan off")
            if move_out:
                lines.append(move_out.rstrip())
            if not is_raw_gcode:
                lines.append("{else}")
                if is_unknown:
                    lines.append("G91")
                    lines.append("G1 Z15 F1200 ; safe relative Z lift (custom printer — preserve gantry height)")
                    lines.append("G90")
                else:
                    lines.append("G90")
                    lines.append(f"G1 Z{max_z:g} F1200 ; lift Z FIRST to full safe ceiling BEFORE any XY move (tall/by-object safe!)")
                lines.append(f"G1 X{park_x:g} F6000 ; stay clear off bed side")
                lines.append(f"G1 X{park_x:g} Y{park_y:g} F6000 ; park head & present print")
                lines.append("M106 P1 S0 ; keep P1 part fan OFF over purge wiper (tall/by-object model)")
                if is_corexy and (has_aux or has_chamber):
                    lines.append("; (Preset) MQTT_COOL_COREXY_AUX_ONLY")
                    if has_aux:
                        lines.append("M106 P2 S255 ; CoreXY aux fan 100pct (P1 stays OFF over chute)")
                    if has_chamber:
                        lines.append("M106 P3 S255 ; CoreXY chamber fan 100pct")
                    lines.append(f"G4 S{cool_sec} ; CoreXY aux+chamber cooldown ({cool_sec}s)")
                    if has_aux:
                        lines.append("M106 P2 S0")
                    if has_chamber:
                        lines.append("M106 P3 S0")
                else:
                    lines.append("; (Preset) MQTT_COOL_PASSIVE_TALL ; passive cooldown without auxiliary/chamber fan over chute")
                lines.append("{endif}")
            if wait_bed_temp is not None:
                notes.append(
                    f"Bezpieczne chłodzenie ~{wait_bed_temp}°C ({cool_sec} s nadmuchu +10 mm z omiataniem; dla wysokich modeli: "
                    + ("samo P2+P3" if (is_corexy and (has_aux or has_chamber)) else "ciche pasywne bez P1 nad wiperem")
                    + ")"
                )
            elif turbo_fan_sec > 0 or explicit_cool_sec:
                notes.append(
                    f"Aktywny nadmuch 100% przez {cool_sec} s (+10 mm z omiataniem; dla wysokich modeli: "
                    + ("samo P2+P3" if (is_corexy and (has_aux or has_chamber)) else "ciche pasywne bez P1 nad wiperem")
                    + ")"
                )
            else:
                notes.append(f"Spokojne dochłodzenie po Anti-Warp ({cool_sec} s)")

    block = "\n".join(lines) + "\n"
    # Eliminate the A1 / A1 mini Z yo-yo by stripping Bambu's factory parking block before Unified Post-Print Cooling
    # while keeping parameter resets (M220 S100, M201.2 K1.0, M73.2 R1.0, M1002 set_gcode_claim_speed_level : 0).
    cleaned_end = _strip_factory_bambu_park_block(end_gcode) if not is_raw_gcode else end_gcode
    out_end = _inject_before_finish_sound_or_m18(cleaned_end, block)
    return _sanitize_end_gcode(out_end, base_printer=base_printer), notes


def _apply_end_lamp_blink(end_gcode: str, blinks: int = 3) -> Tuple[str, List[str]]:
    """Marks the print for 3x visual LED blink on finish.
    - On X1/X1C/X1E: M960 S5 P0/P1 with Bambu-native M400 P450 blinks the toolhead logo lamp directly in G-code.
    - On A1/A1 mini/P1S (where firmware ignores M960 S5): SpoolPilot detects the `; (Preset) Visual LED blink completion alert`
      marker in the .3mf and automatically flashes the physical camera/chamber LED via LAN MQTT (`ledctrl`) on completion!
    """
    n_blinks = max(1, min(10, int(blinks or 3)))
    lines = ["\n; (Preset) Visual LED blink completion alert", "M400"]
    for _ in range(n_blinks):
        lines.extend(["M960 S5 P0", "M400 P450", "M960 S5 P1", "M400 P450"])
    block = "\n".join(lines) + "\n"
    return _inject_before_finish_sound_or_m18(end_gcode, block), [
        f"Dodano sygnał wizualny: {n_blinks}× mrugnięcie LED (MQTT A1/A1 mini/P1S + M960 X1C)"
    ]


def _apply_end_showcase_pose(end_gcode: str, base_printer: str = "") -> Tuple[str, List[str]]:
    """Moves bed forward, parks toolhead cleanly aside (A1 X-48 / A1 mini X-13), and switches lamp ON for photo/camera."""
    env = _detect_printer_envelope(end_gcode, base_printer)
    park_x = env["park_x"]
    park_y = env["park_y"]
    block = (
        "\n; (Preset) Photo / Camera Showcase Pose\n"
        "M400\n"
        "G90\n"
        f"G1 X{park_x:g} F6000 ; clear toolhead off bed side first\n"
        f"G1 X{park_x:g} Y{park_y:g} F6000 ; present print to front with head cleanly out of frame\n"
        "M960 S5 P1 ; lamp ON for clear photo\n"
    )
    return _inject_before_finish_sound_or_m18(end_gcode, block), [
        f"Dodano pozę Foto / Podgląd (stół Y{park_y:g}, głowica X{park_x:g}, lampka ON)"
    ]


def _apply_cool_park_center(
    end_gcode: str,
    is_raw_gcode: bool = False,
    base_printer: str = "",
    raw_max_z: Optional[float] = None,
    target_temp: Optional[int] = None,
) -> Tuple[str, List[str]]:
    """Hovers +10 mm above the printed model (after lifting Z + 15 mm FIRST, strictly guarded against
    print_sequence == 'by object' and max_layer_z > max_z - 5 mm), keeps steppers energized (defers M18),
    and emits evaluated `; (Preset) MQTT_COOL_SWEEP_SAFE ...` bounds so SpoolPilot LAN MQTT continuously
    sweeps 100% airflow over the exact model footprint until bed_temp <= target_c, then lifts Z, parks
    aside, presents the build plate, and disables steppers (M18)."""
    if "; (Preset) Park Center Over Bed for Live MQTT Bed Cooling" in end_gcode:
        return end_gcode, ["Omiatanie LAN MQTT było już obecne (pominięto duplikat)"]

    env = _detect_printer_envelope(end_gcode, base_printer)
    cx = env["center_x"]
    cy = env["center_y"]
    max_z = env["max_z"]
    safe_ceiling = max_z - 5.0
    bed_min = env["bed_min"]
    bed_max_x = env.get("bed_max_x", env["bed_max"])
    bed_max_y = env.get("bed_max_y", env["bed_max"])
    has_aux = bool(env.get("has_aux_fan"))
    has_chamber = bool(env.get("has_chamber_fan"))
    park_x = env["park_x"]
    park_y = env["park_y"]
    t_clamped: Optional[int] = None
    if target_temp is not None:
        try:
            t_clamped = max(20, min(65, int(round(float(target_temp)))))
        except (TypeError, ValueError):
            t_clamped = None
    target_tok = f" TARGET={t_clamped}" if t_clamped is not None else ""
    target_lbl = f"{t_clamped}°C" if t_clamped is not None else "zadanej °C"
    is_corexy = bool(env.get("is_corexy"))
    fan_parts = ["M106 P1 S255 ; 100% part fan ON — SpoolPilot LAN MQTT sweeps & turns OFF at exact target bed temp\n"]
    if has_aux:
        fan_parts.append("M106 P2 S255 ; 100% aux fan ON (CoreXY)\n")
    if has_chamber:
        fan_parts.append("M106 P3 S255 ; 100% chamber fan ON (CoreXY)\n")
    fan_cmds = "".join(fan_parts)
    if is_corexy and (has_aux or has_chamber):
        tall_parts = [
            f"; (Preset) MQTT_COOL_COREXY_AUX_ONLY{target_tok}\n",
            "M106 P1 S0 ; part fan OFF over purge chute (tall/by-object model)\n",
        ]
        if has_aux:
            tall_parts.append("M106 P2 S255 ; 100% aux fan ON (CoreXY tall-model safe cooling)\n")
        if has_chamber:
            tall_parts.append("M106 P3 S255 ; 100% chamber fan ON (CoreXY tall-model safe cooling)\n")
        tall_fan_cmds = "".join(tall_parts)
    else:
        tall_fan_cmds = (
            f"; (Preset) MQTT_COOL_PASSIVE_TALL{target_tok}\n"
            "M106 P1 S0 ; part fan OFF — silent passive cooldown (model too tall for overhead cooling over bed)\n"
        )
    if is_raw_gcode:
        if raw_max_z is not None and raw_max_z <= safe_ceiling:
            z_safe = f"{min(raw_max_z + 15.0, max_z):.2f}"
            z_hover = f"{min(raw_max_z + 10.0, max_z):.2f}"
            z_up = f"{min(raw_max_z + 80.0, max_z):.2f}"
            rad = round(min(48.0, (min(bed_max_x, bed_max_y) - bed_min) * 0.32), 1)
            x_min = max(bed_min, cx - rad)
            x_max = min(bed_max_x, cx + rad)
            y_min = max(bed_min, cy - rad)
            y_max = min(bed_max_y, cy + rad)
            block = (
                f"\n; (Preset) Park Center Over Bed for Live MQTT Bed Cooling{target_tok}\n"
                "M400\n"
                "M104 S0 ; hotend off\n"
                "M140 S0 ; bed heater OFF (live MQTT cooldown)\n"
                f"; (Preset) MQTT_COOL_SWEEP_SAFE XMIN={x_min:.1f} XMAX={x_max:.1f} XMID={cx:.1f} "
                f"YMIN={y_min:.1f} YMAX={y_max:.1f} YMID={cy:.1f} ZUP={z_up} PARKX={park_x:g} PARKY={park_y:g}{target_tok}\n"
                "G90\n"
                f"G1 Z{z_safe} F1200 ; lift Z FIRST (+15mm above model) before any XY move\n"
                f"G1 X{cx:g} Y{cy:g} F6000 ; center part-cooling fan duct directly over print/bed\n"
                f"G1 Z{z_hover} F1200 ; settle safely +10mm (1cm) above tallest layer\n"
                f"{fan_cmds}"
            )
            out = _inject_before_finish_sound_or_m18(end_gcode, block)
            # Keep steppers energized so SpoolPilot LAN MQTT can sweep XY safely & park when cooled
            out = re.sub(
                r"^(\s*M18\b[^\n]*)$",
                r"; \1 ; deferred to SpoolPilot LAN MQTT post-cool park",
                out,
                flags=re.M,
            )
            note = f"Omiatanie +10 mm nad modelem (Z{z_hover} mm, X{cx:g} Y{cy:g}) + nawiew 100% do {target_lbl} (LAN MQTT)"
            return out, [note]

        block = (
            f"\n; (Preset) Park Center Over Bed for Live MQTT Bed Cooling{target_tok}\n"
            "M400\n"
            "M104 S0 ; hotend off\n"
            "M140 S0 ; bed heater OFF (live MQTT cooldown)\n"
            f"{tall_fan_cmds}"
        )
        note = (
            f"Wysoki model / 'by object': chłodzenie CoreXY wyłącznie Aux P2 + Komora P3 do {target_lbl} (P1 wyłączony)"
            if is_corexy
            else f"Wysoki model / 'by object': ciche chłodzenie pasywne do {target_lbl} (P1 wyłączony nad wiperem)"
        )
        return _inject_before_finish_sound_or_m18(end_gcode, block), [note]

    cond = f'max_layer_z <= {safe_ceiling:.1f} && print_sequence != "by object"'
    x_in_min = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.15))}}"
    x_in_max = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.85))}}"
    x_mid = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_center_no_wipe_tower[0]))}}"
    y_in_min = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.15))}}"
    y_in_max = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.85))}}"
    y_mid = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_center_no_wipe_tower[1]))}}"
    z_up_expr = f"{{min(max_layer_z + 80.0, {max_z:.1f})}}"

    block = (
        f"\n; (Preset) Park Center Over Bed for Live MQTT Bed Cooling{target_tok}\n"
        "M400\n"
        "M104 S0 ; hotend off\n"
        "M140 S0 ; bed heater OFF (live MQTT cooldown)\n"
        f"{{if {cond}}}\n"
        f"; (Preset) MQTT_COOL_SWEEP_SAFE XMIN={x_in_min} XMAX={x_in_max} XMID={x_mid} "
        f"YMIN={y_in_min} YMAX={y_in_max} YMID={y_mid} ZUP={z_up_expr} PARKX={park_x:g} PARKY={park_y:g}{target_tok}\n"
        "G90\n"
        f"G1 Z{{min(max_layer_z + 15.0, {max_z:.1f})}} F1200 ; lift Z FIRST (+15mm) before moving over model\n"
        f"G1 X{x_mid} Y{y_mid} F6000 ; center nozzle & wrap-around part-cooling duct directly over print\n"
        f"G1 Z{{min(max_layer_z + 10.0, {max_z:.1f})}} F1200 ; settle safely +10mm (1cm) above tallest layer\n"
        f"{fan_cmds}"
        "{else}\n"
        f"{tall_fan_cmds}"
        "{endif}\n"
    )
    out = _inject_before_finish_sound_or_m18(end_gcode, block)
    # Guard trailing M18 so steppers stay energized ONLY when live MQTT sweep is safe (tall / by-object still run M18!)
    out = re.sub(
        r"^(\s*M18\b[^\n]*)$",
        (
            f"{{if {cond}}}\n"
            "; Keep steppers energized at Z+10mm for SpoolPilot LAN MQTT live cooling sweep (M18 sent after cooldown)\n"
            "{else}\n"
            r"\1"
            "\n{endif}"
        ),
        out,
        flags=re.M,
    )
    tall_desc = "samo Aux P2+Komora P3 (P1 wył.)" if is_corexy else "ciche pasywne (P1 wył. nad wiperem)"
    return out, [
        f"Omiatanie +10 mm nad modelem do {target_lbl} (LAN MQTT, Z≤{safe_ceiling:g} mm; dla wysokich: {tall_desc}) + auto-parkowanie"
    ]


def _apply_hybrid_cool_mqtt_markers(
    end_gcode: str,
    base_printer: str = "",
    target_temp: Optional[int] = None,
) -> Tuple[str, List[str]]:
    """
    Hybrid Dual-Mode Bed Cooling markers (emitted AFTER autonomous G-code timed cooling):
      - Cloud-Safe or PC OFF: printer ALREADY ran overhead G-code timed cooling & parked cleanly (zero stranded head!).
      - Full LAN Developer Mode + PC ON: if bed_temp is STILL > target_temp at FINISH, SpoolPilot LAN MQTT
        smoothly re-enters at ZUP -> (XMID, YMID) -> ZHOVER (+10 mm) and sweeps until the exact real bed
        thermistor hits target_temp, then parks & M18! (Zero overhead crash on tall models.)
    """
    if "; (Preset) Hybrid Dual-Mode Bed Cooling" in end_gcode:
        return end_gcode, ["Hybrydowe chłodzenie dual-mode było już obecne (pominięto duplikat)"]
    env = _detect_printer_envelope(end_gcode, base_printer)
    max_z = env["max_z"]
    safe_ceiling = max_z - 5.0
    bed_min = env["bed_min"]
    bed_max_x = env.get("bed_max_x", env["bed_max"])
    bed_max_y = env.get("bed_max_y", env["bed_max"])
    has_aux = bool(env.get("has_aux_fan"))
    has_chamber = bool(env.get("has_chamber_fan"))
    park_x = env["park_x"]
    park_y = env["park_y"]
    is_corexy = bool(env.get("is_corexy"))
    t_clamped = 35
    if target_temp is not None:
        try:
            t_clamped = max(20, min(65, int(round(float(target_temp)))))
        except (TypeError, ValueError):
            t_clamped = 35
    cond = f'max_layer_z <= {safe_ceiling:.1f} && print_sequence != "by object"'
    x_in_min = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.15))}}"
    x_in_max = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_print_min[0] + first_layer_print_size[0] * 0.85))}}"
    x_mid = f"{{max({bed_min:.1f}, min({bed_max_x:.1f}, first_layer_center_no_wipe_tower[0]))}}"
    y_in_min = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.15))}}"
    y_in_max = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_print_min[1] + first_layer_print_size[1] * 0.85))}}"
    y_mid = f"{{max({bed_min:.1f}, min({bed_max_y:.1f}, first_layer_center_no_wipe_tower[1]))}}"
    z_up_expr = f"{{min(max_layer_z + 80.0, {max_z:.1f})}}"
    z_hover_expr = f"{{min(max_layer_z + 10.0, {max_z:.1f})}}"
    tall_marker = (
        f"; (Preset) MQTT_COOL_COREXY_AUX_ONLY TARGET={t_clamped}\n"
        if (is_corexy and (has_aux or has_chamber))
        else f"; (Preset) MQTT_COOL_PASSIVE_TALL TARGET={t_clamped}\n"
    )
    block = (
        f"\n; (Preset) Hybrid Dual-Mode Bed Cooling (G-code Cloud-Safe + Live LAN MQTT) TARGET={t_clamped}\n"
        f"{{if {cond}}}\n"
        f"; (Preset) MQTT_COOL_SWEEP_SAFE XMIN={x_in_min} XMAX={x_in_max} XMID={x_mid} "
        f"YMIN={y_in_min} YMAX={y_in_max} YMID={y_mid} ZUP={z_up_expr} ZHOVER={z_hover_expr} "
        f"PARKX={park_x:g} PARKY={park_y:g} TARGET={t_clamped}\n"
        "{else}\n"
        f"{tall_marker}"
        "{endif}\n"
    )
    out = _inject_before_finish_sound_or_m18(end_gcode, block)
    return out, [
        f"❄️⚡ Hybrydowe Chłodzenie Auto do {t_clamped}°C (Cloud/Offline: czasówka G-code • LAN Developer: dogaszenie MQTT do dokładnego termistora!)"
    ]


def _merge_diff_list(existing_str: str, new_keys: Any) -> str:
    s = set(x for x in existing_str.split(";") if x)
    s.update(new_keys)
    return ";".join(sorted(s))


def _estimate_preset_cooling_seconds(preset_ids: List[str]) -> int:
    """Computes effective active cooldown duration (seconds) contributed by cooling presets."""
    total = 0
    if "slow_anneal_cooldown" in preset_ids:
        total = max(total, 180)
    if "wait_bed_cool_39" in preset_ids:
        total = max(total, _bed_cool_seconds_for_target(39))
    if "post_print_fan_cool_90s" in preset_ids:
        total = max(total, 90)
    return total


# ---------------------------------------------------------------------------
# Main Application Engine: .3mf and .gcode
# ---------------------------------------------------------------------------

def apply_presets_to_3mf(
    input_path: str,
    output_path: str,
    preset_ids: List[str],
    params: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Applies one or more presets to a Bambu Studio .3mf project file."""
    params = params or {}
    log: List[str] = []

    strip_modifiers = False
    process_ov: Dict[str, Any] = {}
    filament_ov: Dict[str, Any] = {}
    machine_ov: Dict[str, Any] = {}
    layer_injections: List[str] = []
    temp_delta = 0
    bed_first_layer_delta = 0

    with zipfile.ZipFile(input_path, "r") as zin:
        if "Metadata/project_settings.config" not in zin.namelist():
            raise ValueError("Plik .3mf nie zawiera Metadata/project_settings.config (to nie jest projekt Bambu Studio).")
        cfg = json.loads(
            _read_zip_member_capped(zin, "Metadata/project_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8")
        )

        base_printer = str(cfg.get("printer_settings_id") or cfg.get("printer_model") or "")
        is_vase_mode = str(cfg.get("spiral_mode") or "0").strip() == "1"
        start_gcode = cfg.get("machine_start_gcode", "")
        end_gcode = cfg.get("machine_end_gcode", "")
        before_layer = cfg.get("before_layer_change_gcode", "")
        timelapse_gcode = cfg.get("time_lapse_gcode", "")
        has_cool_preset = any(p in preset_ids for p in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown"))
        has_auto_eject = "auto_eject_cool" in preset_ids
        has_cool_park_center = ("cool_park_center_mqtt" in preset_ids) and not has_auto_eject
        pause_layer_nums: List[int] = []
        raw_pause_layers = (params.get("pause_layers") or "").strip()
        if raw_pause_layers:
            for tok in re.split(r"[,;\s]+", raw_pause_layers):
                if tok.isdigit() and int(tok) >= 1:
                    lv = int(tok)
                    if lv not in pause_layer_nums:
                        pause_layer_nums.append(lv)
                        layer_injections.append(
                            f"{{if layer_num == {lv - 1}}}\nM400 U1 ; (Preset) Pause at layer {lv}\n{{endif}}"
                        )
            if pause_layer_nums:
                log.append(f"[Pauza] Przygotowano pauzę M400 U1 na warstwach: {', '.join(map(str, pause_layer_nums))}")

        # Ensure disable_ams_unload_end runs BEFORE anti_ooze_clean_tip regardless of caller ordering
        # so Anti-Ooze runs its safe no-AMS pressure-relief pull + chute wipe + M104 S0 cleanly.
        ordered_preset_ids = list(preset_ids)
        if "disable_ams_unload_end" in ordered_preset_ids and "anti_ooze_clean_tip" in ordered_preset_ids:
            idx_dis = ordered_preset_ids.index("disable_ams_unload_end")
            idx_ao = ordered_preset_ids.index("anti_ooze_clean_tip")
            if idx_dis > idx_ao:
                ordered_preset_ids.pop(idx_dis)
                ordered_preset_ids.insert(idx_ao, "disable_ams_unload_end")
        for pid in ordered_preset_ids:
            if pid == "daily_driver_start":
                start_gcode, notes = _apply_daily_driver_start(start_gcode, base_printer=base_printer)
                log.extend([f"[Codzienny Start] {n}" for n in notes])

            elif pid == "turbo_start_ams":
                start_gcode, notes = _apply_turbo_start_ams(start_gcode)
                log.extend([f"[Turbo Start AMS] {n}" for n in notes])

            elif pid == "parallel_preheat":
                start_gcode, notes = _apply_parallel_preheat(start_gcode)
                log.extend([f"[Grzanie Równoległe] {n}" for n in notes])

            elif pid == "force_full_calibration":
                start_gcode, notes = _apply_force_full_calibration(start_gcode)
                log.extend([f"[Pełna Kalibracja] {n}" for n in notes])

            elif pid == "short_prime_line":
                start_gcode, notes = _apply_short_prime_line(start_gcode, base_printer=base_printer)
                log.extend([f"[Krótka Prime Line] {n}" for n in notes])

            elif pid == "z_offset_plus_002":
                start_gcode, notes = _apply_z_offset_delta(start_gcode, +0.02)
                log.extend([f"[Z-Offset +0.02] {n}" for n in notes])

            elif pid == "z_offset_minus_002":
                start_gcode, notes = _apply_z_offset_delta(start_gcode, -0.02)
                log.extend([f"[Z-Offset -0.02] {n}" for n in notes])

            elif pid == "disable_vibration_sweep":
                start_gcode, notes = _apply_disable_vibration_sweep(start_gcode)
                log.extend([f"[Wibracje OFF] {n}" for n in notes])

            elif pid == "disable_flow_calibration":
                start_gcode, notes = _apply_disable_flow_cal(start_gcode)
                log.extend([f"[Flow Cal OFF] {n}" for n in notes])

            elif pid == "disable_bed_leveling":
                start_gcode, notes = _apply_disable_abl(start_gcode)
                log.extend([f"[ABL OFF] {n}" for n in notes])

            elif pid == "mute_start_sound_only":
                start_gcode, c1 = _mute_m1006(start_gcode)
                log.append(f"[Mute Start] Usunięto {c1} linii M1006 ze startu")

            elif pid == "mute_end_sound_only":
                end_gcode, c2 = _mute_m1006(end_gcode)
                log.append(f"[Mute Koniec] Usunięto {c2} linii M1006 z końca")

            elif pid == "disable_tangle_detect":
                start_gcode, notes = _apply_disable_tangle(start_gcode)
                log.extend([f"[Tangle OFF] {n}" for n in notes])

            elif pid == "disable_plate_detect":
                start_gcode, notes = _apply_disable_plate_detect(start_gcode)
                log.extend([f"[Plate Check OFF] {n}" for n in notes])

            elif pid == "disable_clump_detect":
                timelapse_gcode, notes = _apply_disable_clump_detect(timelapse_gcode)
                machine_ov["time_lapse_gcode"] = timelapse_gcode
                log.extend([f"[Clump Check OFF] {n}" for n in notes])

            elif pid == "disable_spaghetti_detect":
                # Must be injected at layer 0 (before_layer_change_gcode) so it executes AFTER
                # Bambu Studio's automatic 'M981 S1 P20000' that runs right after machine_start_gcode!
                layer_injections.append(
                    "{if layer_num == 0}\nM981 S0 ; (Preset) spaghetti detector off\n{endif}"
                )
                log.append("[Spaghetti OFF] Wstrzyknięto M981 S0 na starcie 1. warstwy (po M981 S1 Bambu)")

            elif pid == "disable_logo_lamp":
                start_gcode, notes = _apply_disable_logo_lamp(start_gcode)
                log.extend([f"[Lampka OFF] {n}" for n in notes])

            elif pid == "disable_pei_z_offset":
                start_gcode, notes = _apply_disable_pei_z_offset(start_gcode)
                log.extend([f"[PEI Offset OFF] {n}" for n in notes])

            elif pid == "disable_motor_noise_cancel":
                start_gcode, notes = _apply_disable_motor_noise_cancel(start_gcode)
                log.extend([f"[Noise Cancel OFF] {n}" for n in notes])

            elif pid == "disable_ams_unload_end":
                end_gcode, notes = _apply_disable_ams_unload_end(end_gcode)
                log.extend([f"[Bez cofania AMS] {n}" for n in notes])

            elif pid == "ultra_start_no_ams":
                start_gcode = ULTRA_START_GCODE_NO_AMS
                log.append("[Ultra Start] Zastąpiono start G-code ekspresowym (~15s, bez ładowania AMS)")

            elif pid == "mute_sounds":
                start_gcode, c1 = _mute_m1006(start_gcode)
                end_gcode, c2 = _mute_m1006(end_gcode)
                log.append(f"[Mute] Usunięto {c1 + c2} komend dźwiękowych M1006")

            elif pid == "skip_nozzle_wipe":
                start_gcode, notes = _apply_skip_nozzle_wipe(start_gcode)
                log.extend([f"[Skip Wipe] {n}" for n in notes])

            elif pid == "half_flush_poop":
                start_gcode, notes = _apply_half_flush(start_gcode)
                log.extend([f"[Poop Saver] {n}" for n in notes])

            elif pid == "bed_heat_soak_2min":
                start_gcode, notes = _apply_bed_heat_soak(start_gcode, 120)
                log.extend([f"[Heat Soak 2 min] {n}" for n in notes])

            elif pid == "plate_textured_pei":
                process_ov["curr_bed_type"] = "Textured PEI Plate"
                log.append("[Płyta] Ustawiono: Textured PEI Plate (Teksturowana)")

            elif pid == "plate_smooth_pei":
                process_ov["curr_bed_type"] = "High Temp Plate"
                if _first_val(cfg, "hot_plate_temp", "0") in ("0", ""):
                    is_petg = "petg" in str(cfg.get("filament_type", "")).lower()
                    t = "70" if is_petg else "60"
                    filament_ov["hot_plate_temp"] = [t]
                    filament_ov["hot_plate_temp_initial_layer"] = [t]
                log.append("[Płyta] Ustawiono: Smooth PEI / High Temp Plate (Gładka)")

            elif pid == "plate_supertack":
                process_ov["curr_bed_type"] = "Supertack Plate"
                is_petg = "petg" in str(cfg.get("filament_type", "")).lower()
                if _first_val(cfg, "supertack_plate_temp", "0") in ("0", ""):
                    t = "70" if is_petg else "45"
                    filament_ov["supertack_plate_temp"] = [t]
                    filament_ov["supertack_plate_temp_initial_layer"] = [t]
                log.append("[Płyta] Ustawiono: Bambu Cool Plate SuperTack")

            elif pid == "plate_3rdparty_peo":
                process_ov["curr_bed_type"] = "High Temp Plate"
                start_gcode, notes = _apply_disable_plate_detect(start_gcode)
                if _first_val(cfg, "hot_plate_temp", "0") in ("0", ""):
                    is_petg = "petg" in str(cfg.get("filament_type", "")).lower()
                    t = "70" if is_petg else "60"
                    filament_ov["hot_plate_temp"] = [t]
                    filament_ov["hot_plate_temp_initial_layer"] = [t]
                log.append("[Płyta] Ustawiono: Zamiennik PEO/PEY (High Temp Plate + QR G39.4 OFF)")

            elif pid == "plate_cool":
                process_ov["curr_bed_type"] = "Cool Plate"
                if _first_val(cfg, "cool_plate_temp", "0") in ("0", ""):
                    is_petg = "petg" in str(cfg.get("filament_type", "")).lower()
                    t = "60" if is_petg else "35"
                    filament_ov["cool_plate_temp"] = [t]
                    filament_ov["cool_plate_temp_initial_layer"] = [t]
                log.append("[Płyta] Ustawiono: Bambu Cool Plate")

            elif pid == "no_prime_line":
                start_gcode, notes = _apply_no_prime_line(start_gcode)
                log.extend([f"[No Prime Line] {n}" for n in notes])

            elif pid == "disable_timelapse":
                timelapse_gcode = ""
                machine_ov["time_lapse_gcode"] = ""
                log.append("[Timelapse OFF] Wyczyszczono time_lapse_gcode")

            elif pid == "strip_slow_modifiers":
                strip_modifiers = True
                log.append("[Modyfikatory] Usunięto ukryte bryły-modyfikatory z modelu")

            elif pid == "speed_benchy_5min":
                strip_modifiers = True
                timelapse_gcode = ""
                process_ov.update({
                    "layer_height": "0.3",
                    "initial_layer_print_height": "0.28",
                    "line_width": "0.5",
                    "outer_wall_line_width": "0.5",
                    "inner_wall_line_width": "0.5",
                    "initial_layer_line_width": "0.5",
                    "top_surface_line_width": "0.48",
                    "sparse_infill_line_width": "0.5",
                    "internal_solid_infill_line_width": "0.5",
                    "wall_loops": "1",
                    "top_shell_layers": "3",
                    "top_shell_thickness": "0.9",
                    "bottom_shell_layers": "2",
                    "bottom_shell_thickness": "0",
                    "sparse_infill_density": "15%",
                    "sparse_infill_pattern": "lightning",
                    "infill_combination": "0",
                    "infill_wall_overlap": "25%",
                    "internal_bridge_support_thickness": "0.8",
                    "top_surface_pattern": "monotonic",
                    "internal_solid_infill_pattern": "monotonic",
                    "ensure_vertical_shell_thickness": "0",
                    "enable_overhang_speed": "0",
                    "detect_narrow_internal_solid_infill": "0",
                    "filter_out_gap_fill": "100",
                    "outer_wall_speed": "380",
                    "inner_wall_speed": "420",
                    "sparse_infill_speed": "450",
                    "internal_solid_infill_speed": "300",
                    "top_surface_speed": "220",
                    "bridge_speed": "110",
                    "gap_infill_speed": "350",
                    "initial_layer_speed": "140",
                    "initial_layer_infill_speed": "180",
                    "travel_speed": "700",
                    "default_acceleration": "18000",
                    "outer_wall_acceleration": "18000",
                    "inner_wall_acceleration": "18000",
                    "top_surface_acceleration": "12000",
                    "initial_layer_acceleration": "12000",
                    "default_jerk": "20",
                    "outer_wall_jerk": "20",
                    "inner_wall_jerk": "20",
                    "infill_jerk": "20",
                    "top_surface_jerk": "15",
                    "initial_layer_jerk": "12",
                    "travel_jerk": "20",
                    "small_perimeter_speed": "100%",
                    "brim_type": "no_brim",
                    "seam_position": "nearest",
                    "enable_arc_fitting": "1",
                    "resolution": "0.03",
                    "only_one_wall_first_layer": "1",
                })
                filament_ov.update({
                    "filament_max_volumetric_speed": ["26"],
                    "nozzle_temperature": ["230"],
                    "nozzle_temperature_initial_layer": ["230"],
                    "filament_flow_ratio": ["0.99"],
                    "fan_min_speed": ["100"],
                    "fan_max_speed": ["100"],
                    "close_fan_the_first_x_layers": ["1"],
                    "slow_down_for_layer_cooling": ["0"],
                })
                machine_ov.update({
                    "max_layer_height": ["0.32"],
                    "machine_max_acceleration_x": ["20000", "20000"],
                    "machine_max_acceleration_y": ["20000", "20000"],
                    "machine_max_acceleration_travel": ["18000", "18000"],
                    "machine_max_acceleration_extruding": ["20000", "20000"],
                    "machine_max_jerk_x": ["20", "20"],
                    "machine_max_jerk_y": ["20", "20"],
                    "wipe": ["0"],
                    "retract_when_changing_layer": ["0"],
                    "retraction_length": ["0.6"],
                    "retraction_speed": ["50"],
                    "deretraction_speed": ["50"],
                    "time_lapse_gcode": "",
                })
                log.append("[SpeedBenchy <5 min] Ustawiono 0.30 mm, 1 ścianę 0.50 mm, 400–500 mm/s, 18k mm/s², AMS zachowany")

            elif pid == "sport_mode_124":
                layer_injections.append(
                    "{if layer_num == 1}\nM220 S124 ; (Preset) Sport 124% from layer 2\n{endif}"
                )
                log.append("[Sport 124%] Wstrzyknięto M220 S124 od 2. warstwy")

            elif pid == "ludicrous_166":
                layer_injections.append(
                    "{if layer_num == 1}\nM220 S166 ; (Preset) Ludicrous 166% from layer 2\n{endif}"
                )
                temp_delta += 10
                log.append("[Ludicrous 166%] Wstrzyknięto M220 S166 od 2. warstwy + podbito temp. o +10°C")

            elif pid == "night_silent_mode":
                start_gcode, c1 = _mute_m1006(start_gcode)
                end_gcode, c2 = _mute_m1006(end_gcode)
                layer_injections.append(
                    "{if layer_num == 1}\nM220 S50 ; (Preset) Night Silent 50%\nM204 S4000 ; soft accel\n{endif}"
                )
                process_ov.update({
                    "default_acceleration": "4000",
                    "outer_wall_acceleration": "3000",
                    "inner_wall_acceleration": "4000",
                    "travel_speed": "300",
                })
                filament_ov.update({
                    "fan_max_speed": ["70"],
                    "fan_min_speed": ["40"],
                })
                log.append(f"[Tryb Nocny] M220 S50, accel 4000, wentylator max 70%, wyciszono {c1 + c2} M1006")

            elif pid == "silk_quality_walls":
                process_ov.update({
                    "outer_wall_speed": "60",
                    "top_surface_speed": "80",
                    "outer_wall_acceleration": "3000",
                    "top_surface_acceleration": "3000",
                    "outer_wall_jerk": "6",
                    "seam_position": "aligned",
                })
                log.append("[Silk / Połysk] Ściana zewn. 60 mm/s, przyspieszenie 3000 mm/s², jerk 6")

            elif pid == "bulletproof_first_layer":
                process_ov.update({
                    "initial_layer_speed": "35",
                    "initial_layer_infill_speed": "50",
                    "initial_layer_acceleration": "1200",
                    "initial_layer_jerk": "6",
                })
                filament_ov.update({
                    "close_fan_the_first_x_layers": ["3"],
                })
                bed_first_layer_delta += 5
                log.append("[Pancerna 1. warstwa] 35 mm/s, 1200 mm/s², brak nawiewu 3 warstwy, stół +5°C")

            elif pid == "temp_boost_10":
                temp_delta += 10
                log.append("[Temp Boost] Podbicie temperatury dyszy o +10°C")

            elif pid in ZHOP_PRESET_IDS:
                if is_vase_mode:
                    log.append("[Vase Mode] Pominięto Z-Hop — tryb spiralny (spiral_mode=1) wymaga ciągłego ekstrudowania")
                    continue
                zm_ov, zf_ov, zp_ov, z_log = _resolve_zhop_preset(pid, params)
                # Expand single-extruder lists to match multi-extruder .3mf configs (e.g. H2D dual nozzle)
                raw_zh = cfg.get("z_hop")
                n_ext = max(1, len(raw_zh) if isinstance(raw_zh, list) else 1)
                for mk, mv in zm_ov.items():
                    machine_ov[mk] = (mv * n_ext) if (isinstance(mv, list) and len(mv) == 1 and n_ext > 1) else mv
                filament_ov.update(zf_ov)
                process_ov.update(zp_ov)
                log.append(z_log)

            elif pid == "keep_bed_warm":
                if has_auto_eject or has_cool_preset or has_cool_park_center:
                    log.append("[Ciepły stół] Pominięto — konflikt z aktywnym chłodzeniem lub Auto-Eject (bezpieczeństwo termiczne)")
                else:
                    end_gcode, notes = _apply_keep_bed_warm(end_gcode, 55)
                    log.extend([f"[Ciepły stół] {n}" for n in notes])

            elif pid == "present_print":
                if has_cool_park_center:
                    log.append("[Prezentacja] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
                elif "end_showcase_pose" in preset_ids:
                    log.append("[Prezentacja] Pominięto — zastąpiono przez Poza Foto (end_showcase_pose)")
                else:
                    end_gcode, notes = _apply_present_print(end_gcode, base_printer=base_printer)
                    log.extend([f"[Prezentacja] {n}" for n in notes])

            elif pid == "auto_eject_cool":
                pass  # Deferred until AFTER unified post-print cooling so Auto-Eject NEVER pushes hot!

            elif pid == "anti_ooze_clean_tip":
                end_gcode, notes = _apply_anti_ooze_clean_tip(end_gcode, base_printer=base_printer)
                log.extend([f"[Anty-nitka] {n}" for n in notes])

            elif pid == "pause_at_layer":
                try:
                    target_layer = max(1, int(params.get("pause_layer", "20")))
                except ValueError:
                    target_layer = 20
                if target_layer not in pause_layer_nums:
                    pause_layer_nums.append(target_layer)
                layer_injections.append(
                    f"{{if layer_num == {target_layer - 1}}}\nM400 U1 ; (Preset) Pause at layer {target_layer}\n{{endif}}"
                )
                log.append(f"[Pauza] Wstawiono M400 U1 na warstwie {target_layer}")

            elif pid in MELODY_PRESET_MAP:
                end_gcode, note = _replace_melody(end_gcode, MELODY_PRESET_MAP[pid])
                log.append(f"[Melodia] {note}")

            elif pid in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown", "cool_park_center_mqtt"):
                pass  # Unified after loop so multiple cooling presets NEVER bounce up-down twice!

            elif pid == "end_lamp_blink_signal":
                end_gcode, notes = _apply_end_lamp_blink(end_gcode, 3)
                log.extend([f"[Mruganie Lampką] {n}" for n in notes])

            elif pid == "end_showcase_pose":
                if has_cool_park_center:
                    log.append("[Poza Foto] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
                else:
                    end_gcode, notes = _apply_end_showcase_pose(end_gcode, base_printer=base_printer)
                    log.extend([f"[Poza Foto] {n}" for n in notes])

            elif pid in FILAMENT_PRESET_SPECS:
                spec = FILAMENT_PRESET_SPECS[pid]
                if spec.get("process_ov"):
                    process_ov.update(spec["process_ov"])
                filament_ov.update(spec["filament_ov"])
                log.append(spec["log"])

        # Apply unified single-motion post-print cooling FIRST (unless Live LAN MQTT sweep supersedes timed cooling!)
        if has_cool_preset and not has_cool_park_center:
            end_gcode, cnotes = _apply_unified_post_cooling(
                end_gcode,
                wait_bed_temp=39 if "wait_bed_cool_39" in preset_ids else None,
                turbo_fan_sec=90 if "post_print_fan_cool_90s" in preset_ids else 0,
                slow_anneal="slow_anneal_cooldown" in preset_ids,
                base_printer=base_printer,
            )
            log.extend([f"[Chłodzenie] {n}" for n in cnotes])
        elif has_cool_preset and has_cool_park_center:
            if "slow_anneal_cooldown" in preset_ids:
                anneal_block = (
                    "\n; (Preset) Anti-Warp 55C Hold (2 min) before Live MQTT Cooling Sweep\n"
                    "M400\nM104 S0\nM106 P1 S0\nM140 S55\nG4 S120\nM140 S0\n"
                )
                end_gcode = _inject_before_finish_sound_or_m18(end_gcode, anneal_block)
                log.append("[Chłodzenie] Anti-Warp 55°C (2 min) przed omiataniem LAN MQTT")
            log.append("[Chłodzenie] Pominięto czasowe chłodzenie G-code — zastąpione przez LIVE omiatanie LAN MQTT")

        if has_cool_park_center:
            end_gcode, cnotes = _apply_cool_park_center(end_gcode, is_raw_gcode=False, base_printer=base_printer)
            log.extend([f"[Chłodzenie LAN MQTT] {n}" for n in cnotes])
        elif "cool_park_center_mqtt" in preset_ids and has_auto_eject:
            log.append("[Chłodzenie LAN MQTT] Pominięto parkowanie na środku — konflikt z Auto-Eject")

        if has_auto_eject:
            eff_ids_for_eject = [p for p in preset_ids if p != "slow_anneal_cooldown"]
            prior_cool = _estimate_preset_cooling_seconds(eff_ids_for_eject) if has_cool_preset else 0
            raw_fil_types = cfg.get("filament_type")
            fil_type_list = (
                [str(x) for x in raw_fil_types]
                if isinstance(raw_fil_types, list)
                else ([str(raw_fil_types)] if raw_fil_types else None)
            )
            end_gcode, notes = _apply_auto_eject(
                end_gcode,
                is_raw_gcode=False,
                base_printer=base_printer,
                prior_cool_sec=prior_cool,
                filament_types=fil_type_list,
            )
            log.extend([f"[Auto-Eject] {n}" for n in notes])

        if is_vase_mode:
            for incompatible_k in ("seam_position", "sparse_infill_density", "sparse_infill_pattern", "wall_loops"):
                if incompatible_k in process_ov:
                    del process_ov[incompatible_k]
            log.append("[Vase Mode] Zachowano oryginalne parametry spiral_mode=1 (szew/wypełnienie/ściany)")

        tcaps = _get_printer_thermal_caps(base_printer)
        nozzle_cap = tcaps["nozzle_max"]
        bed_cap = 75 if tcaps["bed_max"] <= 80 else tcaps["bed_max"]

        # Apply accumulated temperature deltas safely
        raw_nt = cfg.get("nozzle_temperature", ["220"])
        n_filaments = max(1, len(raw_nt) if isinstance(raw_nt, list) else 1)

        def _as_list(val: Any) -> List[str]:
            if isinstance(val, list):
                return [str(x) for x in val]
            if val is None:
                return []
            return [str(val)]

        def _expand(val_list: List[str]) -> List[str]:
            if len(val_list) == 1 and n_filaments > 1:
                return val_list * n_ext_or_fil(val_list)
            return val_list

        def n_ext_or_fil(vl: List[str]) -> int:
            return n_filaments

        if temp_delta:
            for key in ("nozzle_temperature", "nozzle_temperature_initial_layer"):
                base = _expand(_as_list(filament_ov.get(key) or cfg.get(key, ["220"])))
                updated = []
                for v in base:
                    try:
                        val = int(float(v))
                        cap = max(val, min(nozzle_cap, val + temp_delta)) if temp_delta > 0 else max(150, val + temp_delta)
                        updated.append(str(cap))
                    except (ValueError, TypeError):
                        updated.append(v)
                filament_ov[key] = updated

        if bed_first_layer_delta:
            for key in (
                "textured_plate_temp_initial_layer",
                "hot_plate_temp_initial_layer",
                "cool_plate_temp_initial_layer",
                "supertack_plate_temp_initial_layer",
                "eng_plate_temp_initial_layer",
            ):
                src_vals = filament_ov.get(key) if key in filament_ov else cfg.get(key)
                if src_vals is not None:
                    base = _expand(_as_list(src_vals))
                    updated = []
                    for v in base:
                        try:
                            val = int(float(v))
                            if val > 0:
                                nxt = max(val, min(bed_cap, val + bed_first_layer_delta)) if bed_first_layer_delta > 0 else max(0, val + bed_first_layer_delta)
                                updated.append(str(nxt))
                            else:
                                updated.append("0")
                        except (ValueError, TypeError):
                            updated.append(v)
                    filament_ov[key] = updated

        # Finalize G-code fields
        if start_gcode != cfg.get("machine_start_gcode", ""):
            machine_ov["machine_start_gcode"] = start_gcode
        if end_gcode != cfg.get("machine_end_gcode", ""):
            end_gcode = _sanitize_end_gcode(end_gcode, base_printer=base_printer)
            machine_ov["machine_end_gcode"] = end_gcode
        if layer_injections:
            deduped = []
            acc_layer = before_layer
            for inj in layer_injections:
                tok = inj.strip()
                if tok and tok not in acc_layer:
                    deduped.append(inj)
                    acc_layer = acc_layer + "\n" + inj
            if deduped:
                combined = (before_layer.rstrip() + "\n" if before_layer.strip() else "") + "\n".join(deduped) + "\n"
                machine_ov["before_layer_change_gcode"] = combined

        # Expand single-element filament overrides to match filament slot count
        expanded_filament_ov = {k: _expand(v) if isinstance(v, list) else v for k, v in filament_ov.items()}

        # Build plate sync mapping for Metadata/plate_*.json and Metadata/model_settings.config
        _plate_json_map = {
            "Textured PEI Plate": "textured_plate",
            "High Temp Plate": "hot_plate",
            "Supertack Plate": "supertack_plate",
            "Cool Plate": "cool_plate",
            "Engineering Plate": "eng_plate",
        }
        new_bed_type = process_ov.get("curr_bed_type")
        new_plate_json_bed = _plate_json_map.get(new_bed_type, "") if new_bed_type else ""
        needs_reslice = bool(process_ov or expanded_filament_ov or strip_modifiers)
        has_any_change = bool(needs_reslice or machine_ov)

        mods_by_parent_pre: Dict[str, set[str]] = {}
        if strip_modifiers and "Metadata/model_settings.config" in zin.namelist():
            try:
                import xml.etree.ElementTree as _ET
                ms_pre = _read_zip_member_capped(zin, "Metadata/model_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8")
                ms_root_pre = _ET.fromstring(ms_pre)
                for obj_el in ms_root_pre.findall(".//object"):
                    oid = obj_el.attrib.get("id", "")
                    for part_el in obj_el.findall("part"):
                        if part_el.attrib.get("subtype") == "modifier_part" and part_el.attrib.get("id"):
                            mods_by_parent_pre.setdefault(oid, set()).add(part_el.attrib["id"])
            except Exception:
                mods_by_parent_pre = {}

        # Write modified .3mf atomically via temp file so input_path == output_path never truncates input
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_3mf_", suffix=".3mf", dir=str(out_p.parent))
        os.close(tmp_fd)
        updated_md5_map: Dict[str, bytes] = {}
        try:
            with zipfile.ZipFile(tmp_name, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    # Strip stale pre-sliced G-code ONLY when slicer/filament/geometry settings require re-slicing
                    if needs_reslice and (
                        re.match(r"Metadata/plate_\d+\.gcode(\.md5)?$", item.filename)
                        or item.filename == "Metadata/slice_info.config"
                    ):
                        continue

                    lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                    data = _read_zip_member_capped(zin, item, lim)

                    if pause_layer_nums and re.match(r"^Metadata/plate_\d+\.gcode$", item.filename):
                        gtxt = data.decode("utf-8", errors="ignore")
                        for lv in pause_layer_nums:
                            marker = f"M400 U1 ; (Preset) Pause at layer {lv}"
                            if marker in gtxt:
                                continue
                            pat = re.compile(rf"(^(?:;\s*(?:LAYER\s*:|layer\s+num\s*=)\s*{lv}\b|;\s*CHANGE_LAYER\b[^\n]*\n;\s*Z_HEIGHT[^\n]*))", re.M)
                            gtxt_new, nsub = pat.subn(rf"\1\n{marker}", gtxt, count=1)
                            if nsub > 0:
                                gtxt = gtxt_new
                        data = gtxt.encode("utf-8")
                        updated_md5_map[f"{item.filename}.md5"] = hashlib.md5(data).hexdigest().encode("ascii")
                        zout.writestr(item, data)
                        continue

                    if item.filename in updated_md5_map:
                        continue

                    if item.filename == "Metadata/project_settings.config":
                        cfg.update(process_ov)
                        cfg.update(expanded_filament_ov)
                        cfg.update(machine_ov)
                        diffs = cfg.get("different_settings_to_system", [])
                        if isinstance(diffs, list) and len(diffs) >= 3:
                            diffs[0] = _merge_diff_list(diffs[0], process_ov.keys())
                            for idx in range(1, len(diffs) - 1):
                                diffs[idx] = _merge_diff_list(diffs[idx], expanded_filament_ov.keys())
                            diffs[-1] = _merge_diff_list(diffs[-1], machine_ov.keys())
                            cfg["different_settings_to_system"] = diffs
                        data = json.dumps(cfg, indent=4).encode("utf-8")

                    elif (m_fil := re.match(r"Metadata/filament_settings_(\d+)\.config$", item.filename)) and expanded_filament_ov:
                        try:
                            fcfg = json.loads(data.decode("utf-8"))
                            slot_idx = max(0, int(m_fil.group(1)) - 1)
                            for k, v in expanded_filament_ov.items():
                                if isinstance(v, list):
                                    if not v:
                                        continue
                                    picked = v[slot_idx] if slot_idx < len(v) else v[0]
                                    fcfg[k] = [picked]
                                else:
                                    fcfg[k] = v
                            data = json.dumps(fcfg, indent=4).encode("utf-8")
                        except Exception:
                            pass

                    elif re.match(r"Metadata/machine_settings_\d+\.config$", item.filename) and machine_ov:
                        try:
                            mcfg = json.loads(data.decode("utf-8"))
                            mcfg.update(machine_ov)
                            data = json.dumps(mcfg, indent=4).encode("utf-8")
                        except Exception:
                            pass

                    elif (new_plate_json_bed or has_any_change) and re.match(r"Metadata/plate_\d+\.json$", item.filename):
                        try:
                            pj = json.loads(data.decode("utf-8"))
                            if new_plate_json_bed:
                                pj["bed_type"] = new_plate_json_bed
                            if needs_reslice and "gcode_file" in pj:
                                pj["gcode_file"] = ""
                            data = json.dumps(pj).encode("utf-8")
                        except Exception:
                            pass

                    elif item.filename == "Metadata/model_settings.config" and (strip_modifiers or new_plate_json_bed):
                        text = data.decode("utf-8")
                        if strip_modifiers:
                            text = re.sub(r'\s*<part id="\d+" subtype="modifier_part">.*?</part>', "", text, flags=re.S)
                            text = re.sub(r'\s*<part id="\d+" subtype="modifier_part"\s*/>', "", text)
                        if new_plate_json_bed:
                            # Remove per-plate bed_type override from MakerWorld .3mf so project curr_bed_type always wins!
                            text = re.sub(r'\s*<metadata\s+key="bed_type"\s+value="[^"]*"\s*/>', "", text)
                        data = text.encode("utf-8")

                    elif item.filename == "3D/3dmodel.model" and strip_modifiers and mods_by_parent_pre:
                        # Remove ONLY modifier components scoped to their parent object (never delete real solids!)
                        try:
                            import xml.etree.ElementTree as _ET
                            # Preserve original 3MF XML namespace prefixes (default + p: production + custom)
                            # so ElementTree never emits ns0:/ns1: that break Bambu/Orca/Prusa 3MF loaders.
                            _ET.register_namespace("", "http://schemas.microsoft.com/3dmanufacturing/core/2015/02")
                            _ET.register_namespace("p", "http://schemas.microsoft.com/3dmanufacturing/production/2015/06")
                            raw_xml_head = data[:4096].decode("utf-8", errors="ignore")
                            for ns_prefix, ns_uri in re.findall(r'xmlns(?::([A-Za-z0-9_-]+))?="([^"]+)"', raw_xml_head):
                                _ET.register_namespace(ns_prefix or "", ns_uri)
                            m_root = _ET.fromstring(data)
                            for obj_el in m_root.iter():
                                if not obj_el.tag.endswith("}object") and obj_el.tag != "object":
                                    continue
                                target_mids = mods_by_parent_pre.get(obj_el.attrib.get("id", ""))
                                if not target_mids:
                                    continue
                                for comps_el in list(obj_el):
                                    if not comps_el.tag.endswith("}components") and comps_el.tag != "components":
                                        continue
                                    for comp in list(comps_el):
                                        if comp.attrib.get("objectid") in target_mids:
                                            comps_el.remove(comp)
                            data = _ET.tostring(m_root, encoding="utf-8", xml_declaration=True)
                        except Exception:
                            pass

                    zout.writestr(item, data)
                for md5_name, md5_bytes in updated_md5_map.items():
                    zout.writestr(md5_name, md5_bytes)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    os.replace(tmp_name, str(out_p))
    return log


def apply_presets_to_gcode(
    input_path: str,
    output_path: str,
    preset_ids: List[str],
    params: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Applies G-code presets directly to a raw .gcode file."""
    params = params or {}
    in_p = Path(input_path)
    if in_p.stat().st_size > _MAX_ZIP_MEMBER_BYTES:
        raise ValueError(f"Plik .gcode przekracza limit bezpieczeństwa ({_MAX_ZIP_MEMBER_BYTES} B)")
    text = in_p.read_text(encoding="utf-8", errors="ignore")
    log: List[str] = []

    m_pr = re.search(r"^;\s*printer_settings_id\s*=\s*(.+)$", text, flags=re.M)
    base_printer = m_pr.group(1).strip() if m_pr else ""
    has_cool_preset = any(p in preset_ids for p in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown"))
    has_auto_eject = "auto_eject_cool" in preset_ids
    has_cool_park_center = ("cool_park_center_mqtt" in preset_ids) and not has_auto_eject

    def _split_config_block(gcode_txt: str) -> Tuple[str, str]:
        cidx = gcode_txt.find("; CONFIG_BLOCK_START")
        return (gcode_txt[:cidx], gcode_txt[cidx:]) if cidx != -1 else (gcode_txt, "")

    def _apply_to_start_section(gcode_txt: str, fn: Callable[[str], Tuple[str, List[str]]]) -> Tuple[str, List[str]]:
        idx = gcode_txt.find("; MACHINE_START_GCODE_END")
        if idx == -1:
            idx = gcode_txt.find("MACHINE_START_GCODE_END")
        if idx != -1:
            head, tail = gcode_txt[:idx], gcode_txt[idx:]
            head, notes = fn(head)
            return head + tail, notes
        return fn(gcode_txt)

    def _apply_to_end_section(gcode_txt: str, fn: Callable[[str], Tuple[str, List[str]]]) -> Tuple[str, List[str]]:
        exec_part, cfg_part = _split_config_block(gcode_txt)
        idx = exec_part.rfind("MACHINE_END_GCODE_START")
        if idx != -1:
            head, tail = exec_part[:idx], exec_part[idx:]
            tail, notes = fn(tail)
            return head + tail + cfg_part, notes
        exec_out, notes = fn(exec_part)
        return exec_out + cfg_part, notes

    def _inject_at_layer(gcode_txt: str, layer_num_1based: int, snippet: str) -> Tuple[str, bool]:
        # Bambu Studio marks layers with "; layer num/total_layer_count: N/M" or "M73 L{N}"
        pat = rf"(; layer num/total_layer_count:\s*{layer_num_1based}/\d+[^\n]*\n)"
        new_txt, n = re.subn(pat, r"\1" + snippet + "\n", gcode_txt, count=1)
        if n:
            return new_txt, True
        pat2 = rf"(M73 L{layer_num_1based}\b[^\n]*\n)"
        new_txt, n = re.subn(pat2, r"\1" + snippet + "\n", gcode_txt, count=1)
        return new_txt, n > 0

    for pid in preset_ids:
        if pid == "daily_driver_start":
            text, notes = _apply_to_start_section(text, lambda s: _apply_daily_driver_start(s, is_raw_gcode=True, base_printer=base_printer))
            log.extend([f"[Codzienny Start] {n}" for n in notes])

        elif pid == "turbo_start_ams":
            text, notes = _apply_to_start_section(text, _apply_turbo_start_ams)
            log.extend([f"[Turbo Start AMS] {n}" for n in notes])

        elif pid == "parallel_preheat":
            text, notes = _apply_to_start_section(text, _apply_parallel_preheat)
            log.extend([f"[Grzanie Równoległe] {n}" for n in notes])

        elif pid == "force_full_calibration":
            text, notes = _apply_to_start_section(text, _apply_force_full_calibration)
            log.extend([f"[Pełna Kalibracja] {n}" for n in notes])

        elif pid == "short_prime_line":
            text, notes = _apply_to_start_section(text, lambda s: _apply_short_prime_line(s, is_raw_gcode=True, base_printer=base_printer))
            log.extend([f"[Krótka Prime Line] {n}" for n in notes])

        elif pid == "z_offset_plus_002":
            text, notes = _apply_to_start_section(text, lambda s: _apply_z_offset_delta(s, +0.02))
            log.extend([f"[Z-Offset +0.02] {n}" for n in notes])

        elif pid == "z_offset_minus_002":
            text, notes = _apply_to_start_section(text, lambda s: _apply_z_offset_delta(s, -0.02))
            log.extend([f"[Z-Offset -0.02] {n}" for n in notes])

        elif pid == "disable_vibration_sweep":
            text, notes = _apply_to_start_section(text, _apply_disable_vibration_sweep)
            log.extend([f"[Wibracje OFF] {n}" for n in notes])

        elif pid == "disable_flow_calibration":
            text, notes = _apply_to_start_section(text, _apply_disable_flow_cal)
            log.extend([f"[Flow Cal OFF] {n}" for n in notes])

        elif pid == "disable_bed_leveling":
            text, notes = _apply_to_start_section(text, _apply_disable_abl)
            log.extend([f"[ABL OFF] {n}" for n in notes])

        elif pid == "mute_start_sound_only":
            idx = text.find("MACHINE_START_GCODE_END")
            if idx != -1:
                head, tail = text[:idx], text[idx:]
                head, c1 = _mute_m1006(head)
                text = head + tail
                log.append(f"[Mute Start] Usunięto {c1} linii M1006 ze startu")
            else:
                text, c1 = _mute_m1006(text)
                log.append(f"[Mute Start] Usunięto {c1} linii M1006")

        elif pid == "mute_end_sound_only":
            exec_part, cfg_part = _split_config_block(text)
            idx = exec_part.rfind("MACHINE_END_GCODE_START")
            if idx != -1:
                head, tail = exec_part[:idx], exec_part[idx:]
                tail, c2 = _mute_m1006(tail)
                text = head + tail + cfg_part
                log.append(f"[Mute Koniec] Usunięto {c2} linii M1006 z końca")
            else:
                log.append("[Mute Koniec] Nie znaleziono sekcji końca druku")

        elif pid == "disable_tangle_detect":
            text, notes = _apply_to_start_section(text, _apply_disable_tangle)
            log.extend([f"[Tangle OFF] {n}" for n in notes])

        elif pid == "disable_plate_detect":
            text, notes = _apply_to_start_section(text, _apply_disable_plate_detect)
            log.extend([f"[Plate Check OFF] {n}" for n in notes])

        elif pid == "disable_clump_detect":
            exec_part, cfg_part = _split_config_block(text)
            clump_start_re = re.compile(
                r"(?:;\s*SKIPTYPE:\s*head_wrap_detect\s*\r?\n)?(?:M622\.1\s+S1\s*\r?\n)?M1002\s+judge_flag\s+g39_(?:3rd_layer_detect|detection)_flag[^\n]*(?:\n|$)"
            )
            exec_new, n = _remove_balanced_m622_blocks(
                exec_part,
                clump_start_re,
                "; (Preset) Clump detect skipped\n",
            )
            text = exec_new + cfg_part
            log.append(f"[Clump Check OFF] Wyłączono {n} bloków sprawdzania zatorów G39")

        elif pid == "disable_spaghetti_detect":
            exec_part, cfg_part = _split_config_block(text)
            exec_new, n = re.subn(r"\bM981 S1\b", "M981 S0", exec_part)
            text = exec_new + cfg_part
            log.append(f"[Spaghetti OFF] Wyłączono M981 S1 ({n}x)")

        elif pid == "disable_logo_lamp":
            text, notes = _apply_to_start_section(text, _apply_disable_logo_lamp)
            log.extend([f"[Lampka OFF] {n}" for n in notes])

        elif pid == "disable_pei_z_offset":
            text, notes = _apply_to_start_section(text, _apply_disable_pei_z_offset)
            log.extend([f"[PEI Offset OFF] {n}" for n in notes])

        elif pid == "disable_motor_noise_cancel":
            text, notes = _apply_to_start_section(text, _apply_disable_motor_noise_cancel)
            log.extend([f"[Noise Cancel OFF] {n}" for n in notes])

        elif pid == "disable_ams_unload_end":
            text, notes = _apply_to_end_section(text, _apply_disable_ams_unload_end)
            log.extend([f"[Bez cofania AMS] {n}" for n in notes])

        elif pid == "mute_sounds":
            exec_part, cfg_part = _split_config_block(text)
            exec_part, cnt = _mute_m1006(exec_part)
            text = exec_part + cfg_part
            log.append(f"[Mute] Usunięto {cnt} linii M1006")

        elif pid == "skip_nozzle_wipe":
            text, notes = _apply_to_start_section(text, _apply_skip_nozzle_wipe)
            log.extend([f"[Skip Wipe] {n}" for n in notes])

        elif pid == "half_flush_poop":
            text, notes = _apply_to_start_section(text, _apply_half_flush)
            log.extend([f"[Poop Saver] {n}" for n in notes])

        elif pid == "bed_heat_soak_2min":
            text, notes = _apply_to_start_section(text, lambda s: _apply_bed_heat_soak(s, 120))
            log.extend([f"[Heat Soak 2 min] {n}" for n in notes])

        elif pid == "no_prime_line":
            text, notes = _apply_to_start_section(text, lambda s: _apply_no_prime_line(s, is_raw_gcode=True))
            log.extend([f"[No Prime Line] {n}" for n in notes])

        elif pid == "disable_timelapse":
            # Bambu Studio 2025/2026 wraps BOTH timelapse and head_wrap_detect inside a single
            # `; SKIPPABLE_START` .. `; SKIPPABLE_END` pair under `;===== date: ...`.
            # Remove through `; SKIPPABLE_END` when present (preserving following layer `G1 Z`),
            # and fall back to a balanced `M622..M623` removal for pre-2025 G-code without SKIPPABLE_END.
            exec_part, cfg_part = _split_config_block(text)
            n_skip = 0
            def _strip_tl_skippable_counted(m: re.Match) -> str:
                nonlocal n_skip
                if "SKIPPABLE_START" in m.group(0):
                    n_skip += 1
                    return "; (Preset) Timelapse removed\n"
                return m.group(0)

            new_exec = re.sub(
                r";={10,}\s*date:[^\n]*\n(?:(?!;={10,}\s*date:|;\s*(?:CHANGE_LAYER|LAYER_CHANGE)\b).)*?;\s*SKIPPABLE_END[^\n]*\r?\n",
                _strip_tl_skippable_counted,
                exec_part,
                flags=re.S,
            )
            n = n_skip
            if n == 0:
                tl_start_re = re.compile(r";={10,}\s*date:[^\n]*\n")
                new_exec, n = _remove_balanced_m622_blocks(
                    exec_part,
                    tl_start_re,
                    "; (Preset) Timelapse removed\n",
                )
            if n:
                text = new_exec + cfg_part
                log.append(f"[Timelapse OFF] Usunięto {n} bloków timelapse (zachowano ruchy warstw G1 Z)")
            else:
                log.append("[Timelapse OFF] Brak bloków timelapse w tym G-code")

        elif pid == "sport_mode_124":
            text, ok = _inject_at_layer(text, 2, "M220 S124 ; (Preset) Sport 124%")
            log.append("[Sport 124%] Wstrzyknięto M220 S124 na 2. warstwie" if ok else "[Sport 124%] Nie znaleziono znacznika 2. warstwy")

        elif pid == "ludicrous_166":
            text, ok = _inject_at_layer(text, 2, "M220 S166 ; (Preset) Ludicrous 166%")
            # Also boost M104/M109 print temps >= 180 by +10C
            def _bump(m: re.Match) -> str:
                cmd, val = m.group(1), int(m.group(2))
                if 180 <= val <= 250:
                    return f"{cmd} S{min(260, val + 10)}"
                return m.group(0)
            exec_part, cfg_part = _split_config_block(text)
            text = re.sub(r"\b(M104|M109)\s+S(\d+)\b", _bump, exec_part) + cfg_part
            log.append("[Ludicrous 166%] M220 S166 od 2. warstwy + temp. druku +10°C" if ok else "[Ludicrous 166%] Podbita temp., brak znacznika 2. warstwy")

        elif pid == "night_silent_mode":
            exec_part, cfg_part = _split_config_block(text)
            exec_part, cnt = _mute_m1006(exec_part)
            exec_part, ok = _inject_at_layer(exec_part, 2, "M220 S50 ; (Preset) Night Silent 50%\nM204 S4000")
            # Cap M204 S... above 4000
            def _cap_acc(m: re.Match) -> str:
                val = int(m.group(1))
                return f"M204 S{min(val, 4000)}"
            text = re.sub(r"\bM204 S(\d+)\b", _cap_acc, exec_part) + cfg_part
            log.append(f"[Tryb Nocny] M220 S50, M204<=4000, wyciszono {cnt} M1006")

        elif pid == "temp_boost_10":
            cnt = 0
            def _bump_t(m: re.Match) -> str:
                nonlocal cnt
                cmd, val = m.group(1), int(m.group(2))
                if 180 <= val <= 250:
                    cnt += 1
                    return f"{cmd} S{min(260, val + 10)}"
                return m.group(0)
            exec_part, cfg_part = _split_config_block(text)
            text = re.sub(r"\b(M104|M109)\s+S(\d+)\b", _bump_t, exec_part) + cfg_part
            log.append(f"[Temp Boost] Podbita temperatura (+10°C) w {cnt} komendach")

        elif pid == "keep_bed_warm":
            if has_auto_eject or has_cool_preset or has_cool_park_center:
                log.append("[Ciepły stół] Pominięto — konflikt z aktywnym chłodzeniem lub Auto-Eject (bezpieczeństwo termiczne)")
            else:
                text, notes = _apply_to_end_section(text, lambda s: _apply_keep_bed_warm(s, 55))
                log.extend([f"[Ciepły stół] {n}" for n in notes])

        elif pid == "present_print":
            if has_cool_park_center:
                log.append("[Prezentacja] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
            elif "end_showcase_pose" in preset_ids:
                log.append("[Prezentacja] Pominięto — zastąpiono przez Poza Foto (end_showcase_pose)")
            else:
                text, notes = _apply_to_end_section(text, lambda s: _apply_present_print(s, base_printer=base_printer))
                log.extend([f"[Prezentacja] {n}" for n in notes])

        elif pid == "auto_eject_cool":
            pass  # Deferred until AFTER unified post-print cooling!

        elif pid == "anti_ooze_clean_tip":
            ao_raw_max_z = _extract_safe_raw_max_z(text)
            ao_raw_by_obj = bool(re.search(r"print_sequence\s*=\s*by\s+object", text, re.IGNORECASE))
            text, notes = _apply_to_end_section(
                text,
                lambda s: _apply_anti_ooze_clean_tip(
                    s,
                    is_raw_gcode=True,
                    base_printer=base_printer,
                    raw_max_z=ao_raw_max_z,
                    raw_by_object=ao_raw_by_obj,
                ),
            )
            log.extend([f"[Anty-nitka] {n}" for n in notes])

        elif pid == "pause_at_layer":
            try:
                target_layer = max(1, int(params.get("pause_layer", "20")))
            except ValueError:
                target_layer = 20
            text, ok = _inject_at_layer(text, target_layer, f"M400 U1 ; (Preset) Pause at layer {target_layer}")
            log.append(f"[Pauza] Wstawiono M400 U1 na warstwie {target_layer}" if ok else f"[Pauza] Nie znaleziono warstwy {target_layer}")

        elif pid in MELODY_PRESET_MAP:
            mkey = MELODY_PRESET_MAP[pid]
            exec_part, cfg_part = _split_config_block(text)
            idx = exec_part.rfind("MACHINE_END_GCODE_START")
            if idx != -1:
                head, tail = exec_part[:idx], exec_part[idx:]
                tail, note = _replace_melody(tail, mkey)
                text = head + tail + cfg_part
            else:
                exec_part, note = _replace_melody(exec_part, mkey)
                text = exec_part + cfg_part
            log.append(f"[Melodia] {note}")

        elif pid in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown", "cool_park_center_mqtt"):
            pass  # Unified below

        elif pid in ("end_lamp_blink_signal", "end_showcase_pose"):
            if pid == "end_showcase_pose" and has_cool_park_center:
                log.append("[Poza Foto] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
                continue
            exec_part, cfg_part = _split_config_block(text)
            idx = exec_part.rfind("MACHINE_END_GCODE_START")
            head, tail = (exec_part[:idx], exec_part[idx:]) if idx != -1 else ("", exec_part)
            if pid == "end_lamp_blink_signal":
                tail, notes = _apply_end_lamp_blink(tail, 3)
            else:
                tail, notes = _apply_end_showcase_pose(tail, base_printer=base_printer)
            text = head + tail + cfg_part
            log.extend([f"[{PRESET_BY_ID[pid].name}] {n}" for n in notes])

        else:
            p = PRESET_BY_ID.get(pid)
            if p and not p.supports_gcode:
                log.append(f"[{p.name}] Pominięto — ten preset działa tylko na projektach .3mf (wymaga cięcia)")

    raw_max_z = _extract_safe_raw_max_z(text) if (has_cool_preset or has_auto_eject or has_cool_park_center) else None
    if has_cool_preset and not has_cool_park_center:
        exec_part, cfg_part = _split_config_block(text)
        idx = exec_part.rfind("MACHINE_END_GCODE_START")
        head, tail = (exec_part[:idx], exec_part[idx:]) if idx != -1 else ("", exec_part)
        tail, cnotes = _apply_unified_post_cooling(
            tail,
            wait_bed_temp=39 if "wait_bed_cool_39" in preset_ids else None,
            turbo_fan_sec=90 if "post_print_fan_cool_90s" in preset_ids else 0,
            slow_anneal="slow_anneal_cooldown" in preset_ids,
            is_raw_gcode=True,
            raw_max_z=raw_max_z,
            base_printer=base_printer,
        )
        text = head + tail + cfg_part
        log.extend([f"[Chłodzenie] {n}" for n in cnotes])
    elif has_cool_preset and has_cool_park_center:
        if "slow_anneal_cooldown" in preset_ids:
            anneal_block = (
                "\n; (Preset) Anti-Warp 55C Hold (2 min) before Live MQTT Cooling Sweep\n"
                "M400\nM104 S0\nM106 P1 S0\nM140 S55\nG4 S120\nM140 S0\n"
            )
            text, _ = _apply_to_end_section(text, lambda s: (_inject_before_finish_sound_or_m18(s, anneal_block), []))
            log.append("[Chłodzenie] Anti-Warp 55°C (2 min) przed omiataniem LAN MQTT")
        log.append("[Chłodzenie] Pominięto czasowe chłodzenie G-code — zastąpione przez LIVE omiatanie LAN MQTT")

    if has_cool_park_center:
        text, cnotes = _apply_to_end_section(
            text,
            lambda s: _apply_cool_park_center(
                s,
                is_raw_gcode=True,
                base_printer=base_printer,
                raw_max_z=raw_max_z,
            ),
        )
        log.extend([f"[Chłodzenie LAN MQTT] {n}" for n in cnotes])
    elif "cool_park_center_mqtt" in preset_ids and has_auto_eject:
        log.append("[Chłodzenie LAN MQTT] Pominięto parkowanie na środku — konflikt z Auto-Eject")

    if has_auto_eject:
        eff_ids_for_eject = [p for p in preset_ids if p != "slow_anneal_cooldown"]
        prior_cool = _estimate_preset_cooling_seconds(eff_ids_for_eject) if has_cool_preset else 0
        raw_eject_meta = _extract_safe_raw_eject_meta(text)
        text, notes = _apply_to_end_section(
            text,
            lambda s: _apply_auto_eject(
                s,
                is_raw_gcode=True,
                base_printer=base_printer,
                prior_cool_sec=prior_cool,
                raw_max_z=raw_max_z,
                raw_eject_meta=raw_eject_meta,
            ),
        )
        log.extend([f"[Auto-Eject] {n}" for n in notes])

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_gcode_", suffix=".gcode", dir=str(out_p.parent))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, str(out_p))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return log


# ---------------------------------------------------------------------------
# Bambu Studio CLI Integration (Re-slice & Time Benchmark)
# ---------------------------------------------------------------------------

def slice_with_bambu_cli(path_3mf: str, export_baked_3mf: bool = False) -> Dict[str, Any]:
    """Runs Bambu Studio CLI headless slicing to measure exact print time & optionally bake G-code."""
    bambu_exe = _get_bambu_exe()
    if not bambu_exe:
        return {"ok": False, "error": "Nie znaleziono bambu-studio.exe"}

    with tempfile.TemporaryDirectory(prefix="bambu_mod_slice_") as tmpdir:
        cmd = [str(bambu_exe), "--slice", "0", "--outputdir", tmpdir]
        if export_baked_3mf:
            cmd += ["--export-3mf", "baked.3mf"]
        cmd.append(path_3mf)

        run_kw: Dict[str, Any] = {"timeout": 45, "check": False, "capture_output": True}
        if os.name == "nt":
            run_kw["creationflags"] = 0x08000000
        try:
            proc = subprocess.run(cmd, **run_kw)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Przekroczono limit czasu cięcia (45s)"}

        res_file = Path(tmpdir) / "result.json"
        gcodes = sorted(Path(tmpdir).glob("plate_*.gcode"))
        gcode_file = gcodes[0] if gcodes else (Path(tmpdir) / "plate_1.gcode")
        if not res_file.exists() or not gcode_file.exists():
            return {"ok": False, "error": f"Bambu Studio CLI nie wygenerował wyniku (kod {proc.returncode})"}

        res = json.loads(res_file.read_text(encoding="utf-8", errors="ignore"))
        header = ""
        with open(gcode_file, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(12):
                line = f.readline()
                if not line:
                    break
                header += line

        m_time = re.search(r"model printing time:\s*([^;]+);\s*total estimated time:\s*([^\r\n]+)", header)
        m_layers = re.search(r"total layer number:\s*(\d+)", header)
        m_weight = re.search(r"total filament weight \[g\]\s*:\s*([^\r\n]+)", header)

        if export_baked_3mf and (Path(tmpdir) / "baked.3mf").exists():
            # Preserve printer_model_id if blanked by CLI
            orig_model_id = ""
            try:
                with zipfile.ZipFile(path_3mf, "r") as zo:
                    if "Metadata/slice_info.config" in zo.namelist():
                        m = re.search(
                            r'key="printer_model_id" value="([^"]+)"',
                            _read_zip_member_capped(zo, "Metadata/slice_info.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="ignore"),
                        )
                        if m:
                            orig_model_id = m.group(1)
            except Exception:
                pass

            baked_src = Path(tmpdir) / "baked.3mf"
            out_p = Path(path_3mf)
            tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_baked_", suffix=".3mf", dir=str(out_p.parent))
            os.close(tmp_fd)
            try:
                with zipfile.ZipFile(baked_src, "r") as zin, zipfile.ZipFile(tmp_name, "w", zipfile.ZIP_DEFLATED) as zout:
                    for item in zin.infolist():
                        lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                        data = _read_zip_member_capped(zin, item, lim)
                        if item.filename == "Metadata/slice_info.config" and orig_model_id:
                            txt = data.decode("utf-8", errors="ignore").replace('key="printer_model_id" value=""', f'key="printer_model_id" value="{orig_model_id}"')
                            data = txt.encode("utf-8")
                        zout.writestr(item, data)
                os.replace(tmp_name, str(out_p))
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

        sliced_plates = res.get("sliced_plates") or []
        plate = sliced_plates[0] if (isinstance(sliced_plates, list) and sliced_plates) else {}
        return {
            "ok": True,
            "model_time": m_time.group(1).strip() if m_time else f"{int(plate.get('main_predication', 0))}s",
            "total_time": m_time.group(2).strip() if m_time else f"{int(plate.get('total_predication', 0))}s",
            "main_sec": plate.get("main_predication", 0),
            "total_sec": plate.get("total_predication", 0),
            "layers": int(m_layers.group(1)) if m_layers else 0,
            "weight_g": round(_sum_gcode_floats(m_weight.group(1)), 2) if m_weight else 0.0,
        }


def _sum_gcode_floats(raw: str) -> float:
    """Sum one or more float tokens (e.g. multicolor '12.34, 5.67') from G-code headers."""
    total = 0.0
    for tok in re.split(r"[,;\s]+", str(raw or "").strip()):
        if not tok:
            continue
        try:
            v = float(tok)
            if v == v and abs(v) != float("inf"):
                total += v
        except ValueError:
            pass
    return total


def open_in_bambu_studio(file_path: str) -> None:
    bambu_exe = _get_bambu_exe()
    if bambu_exe and os.path.isfile(file_path):
        subprocess.Popen([str(bambu_exe), file_path])


# ---------------------------------------------------------------------------
# Custom Preset Combos Persistence
# ---------------------------------------------------------------------------

def _get_custom_combos_path() -> Path:
    for env_key in ("SPOOLPILOT_DATA_DIR", "BAMBUSPOOL_DATA_DIR"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            dd = Path(raw)
            dd.mkdir(parents=True, exist_ok=True)
            return dd / "gcode_studio_combos.json"
    try:
        from ..db import get_data_dir
        dd = get_data_dir()
        dd.mkdir(parents=True, exist_ok=True)
        return dd / "gcode_studio_combos.json"
    except Exception:
        fallback = Path.home() / ".spoolpilot"
        try:
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback / "gcode_studio_combos.json"
        except Exception:
            return CUSTOM_PRESETS_FILE


def load_custom_combos() -> Dict[str, List[str]]:
    p = _get_custom_combos_path()
    if not p.exists():
        return {
            "☕ Codzienny Express (AMS Safe)": ["daily_driver_start", "disable_clump_detect", "mute_start_sound_only"],
            "🌙 Tryb Nocny Totalny (Cisza + Ciemno)": ["daily_driver_start", "mute_sounds", "disable_logo_lamp", "night_silent_mode"],
            "🔁 Druk Seryjny (Ten sam kolor, bez cofania AMS)": ["daily_driver_start", "disable_bed_leveling", "disable_ams_unload_end", "keep_bed_warm"],
            "💧 PETG Bezproblemowy (HF Tuned + Z+0.02)": ["tuned_petg_hf", "z_offset_plus_002", "daily_driver_start"],
            "🎨 PLA Matte Idealny (Mocne warstwy Z)": ["tuned_pla_matte", "daily_driver_start", "disable_clump_detect"],
        }
    try:
        parsed = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(parsed, dict):
            return {str(k): [str(x) for x in v] for k, v in parsed.items() if isinstance(v, list)}
        return {}
    except Exception:
        return {}


def save_custom_combos(combos: Dict[str, List[str]]) -> None:
    p = _get_custom_combos_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_combos_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(combos, indent=2, ensure_ascii=False))
        os.replace(tmp_name, str(p))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Permanent Bambu Studio User Printer Profile Exporter
# ---------------------------------------------------------------------------

def _load_system_a1m_templates() -> Tuple[str, str, str, str]:
    """Loads live Bambu Studio A1 mini 0.4 nozzle start/end/timelapse/before_layer templates."""
    cand_dirs: List[Path] = []
    root = _get_bambu_studio_root()
    if root is not None:
        cand_dirs.append(root / "system" / "BBL" / "machine")
    exe = _get_bambu_exe()
    if exe is not None:
        cand_dirs.append(exe.parent / "resources" / "profiles" / "BBL" / "machine")

    sys_m: Optional[Path] = None
    probe = "Bambu Lab A1 mini 0.4 nozzle template machine_start_gcode.json"
    for d in cand_dirs:
        if (d / probe).is_file():
            sys_m = d
            break
    if sys_m is None:
        raise FileNotFoundError("Nie znaleziono systemowych szablonów Bambu Lab A1 mini w Bambu Studio.")

    start_g = json.loads((sys_m / "Bambu Lab A1 mini 0.4 nozzle template machine_start_gcode.json").read_text(encoding="utf-8")).get("machine_start_gcode", "")
    end_g = json.loads((sys_m / "Bambu Lab A1 mini 0.4 nozzle template machine_end_gcode.json").read_text(encoding="utf-8")).get("machine_end_gcode", "")
    tl_g = json.loads((sys_m / "Bambu Lab A1 mini 0.4 nozzle template time_lapse_gcode.json").read_text(encoding="utf-8")).get("time_lapse_gcode", "")
    return start_g, end_g, tl_g, ""


ZHOP_PRESET_IDS = frozenset({
    "zhop_off",
    "zhop_spiral_04",
    "zhop_slope_04",
    "zhop_overhang_06",
    "zhop_safe_08",
    "zhop_miniatures_02",
    "zhop_custom",
    "tree_support_antiknock",
})

VALID_ZHOP_TYPES = ("Auto Lift", "Spiral Lift", "Slope Lift", "Normal Lift")


def _format_zhop_mm(val: float) -> str:
    """Formats a Z-hop height in mm cleanly for Bambu Studio JSON (e.g. 0 -> '0', 0.40 -> '0.4', 0.16 -> '0.16')."""
    clamped = max(0.0, min(2.0, round(float(val), 2)))
    if clamped == 0.0:
        return "0"
    return f"{clamped:g}"


def _resolve_zhop_preset(
    pid: str,
    params: Optional[Dict[str, str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], str]:
    """Resolves a Z-hop preset ID into (machine_ov, filament_ov, process_ov, log_msg) using exact Bambu Studio keys."""
    params = params or {}
    if pid == "zhop_off":
        return (
            {"z_hop": ["0"], "retract_lift_above": ["0"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0"]},
            {},
            "[Z-Hop OFF] Wyłączono podskok Z (z_hop=0 mm — płaskie PLA / max ostrość)",
        )
    if pid == "zhop_spiral_04":
        return (
            {"z_hop": ["0.4"], "z_hop_types": ["Spiral Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.4"], "filament_z_hop_types": ["Spiral Lift"]},
            {},
            "[Z-Hop Spiral 0.4 mm] Spiral Lift 0.4 mm (powyżej 0.2 mm — anty-nitka PETG / PLA)",
        )
    if pid == "zhop_slope_04":
        return (
            {"z_hop": ["0.4"], "z_hop_types": ["Slope Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.4"], "filament_z_hop_types": ["Slope Lift"]},
            {},
            "[Z-Hop Slope 0.4 mm] Slope Lift 0.4 mm (powyżej 0.2 mm — gładkie szwy / PLA Silk)",
        )
    if pid == "zhop_overhang_06":
        return (
            {"z_hop": ["0.6"], "z_hop_types": ["Spiral Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.6"], "filament_z_hop_types": ["Spiral Lift"]},
            {"reduce_crossing_wall": "1"},
            "[Z-Hop Nawisy 0.6 mm] Spiral Lift 0.6 mm (powyżej 0.2 mm) + omijanie ścian (anty-szorowanie)",
        )
    if pid == "zhop_safe_08":
        return (
            {"z_hop": ["0.8"], "z_hop_types": ["Normal Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.8"], "filament_z_hop_types": ["Normal Lift"]},
            {"reduce_crossing_wall": "1"},
            "[Z-Hop Wysoki 0.8 mm] Normal Lift 0.8 mm (powyżej 0.2 mm) + omijanie ścian (wysokie modele & podpory)",
        )
    if pid == "tree_support_antiknock":
        return (
            {"z_hop": ["0.6"], "z_hop_types": ["Spiral Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.6"], "filament_z_hop_types": ["Spiral Lift"]},
            {
                "sparse_infill_pattern": "gyroid",
                "reduce_crossing_wall": "1",
                "enable_support": "1",
                "support_type": "tree(auto)",
                "support_style": "tree_strong",
                "tree_support_wall_count": "2",
                "tree_support_branch_diameter": "3",
                "tree_support_branch_diameter_angle": "6",
                "tree_support_brim_width": "8",
                "support_interface_top_layers": "2",
                "support_top_z_distance": "0.22",
            },
            "[Podpory Drzewiaste Anty-Łamanie — Pełna Prędkość] Tree Strong (2 ściany, Ø3 mm, Brim 8 mm) + Gyroid + omijanie ścian + Spiral Lift 0.6 mm (0% zwalniania!)",
        )
    if pid == "zhop_miniatures_02":
        return (
            {"z_hop": ["0.2"], "z_hop_types": ["Spiral Lift"], "retract_lift_above": ["0.16"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0.2"], "filament_z_hop_types": ["Spiral Lift"]},
            {},
            "[Z-Hop Miniatury 0.2 mm] Spiral Lift 0.2 mm (powyżej 0.16 mm — dysza 0.2 mm / detale)",
        )
    # zhop_custom
    raw = str(params.get("zhop_mm", "0.6")).strip().replace(",", ".")
    try:
        mm_val = float(raw)
    except (ValueError, TypeError):
        mm_val = 0.6
    mm_str = _format_zhop_mm(mm_val)
    if mm_str == "0":
        return (
            {"z_hop": ["0"], "retract_lift_above": ["0"], "retract_lift_below": ["0"]},
            {"filament_z_hop": ["0"]},
            {},
            "[Z-Hop Własny] Ustawiono z_hop=0 mm (wyłączony)",
        )
    return (
        {"z_hop": [mm_str], "z_hop_types": ["Spiral Lift"], "retract_lift_above": ["0.2"], "retract_lift_below": ["0"]},
        {"filament_z_hop": [mm_str], "filament_z_hop_types": ["Spiral Lift"]},
        {},
        f"[Z-Hop Własny] Ustawiono z_hop={mm_str} mm (Spiral Lift, powyżej 0.2 mm)",
    )


def save_as_bambu_printer_profile(
    profile_name: str,
    preset_ids: List[str],
    params: Optional[Dict[str, str]] = None,
) -> Tuple[List[str], List[str]]:
    """
    Applies the chosen G-code presets to Bambu Studio's stock A1 mini 0.4 nozzle
    templates and saves a permanent User Printer Profile in Bambu Studio!
    Returns (saved_paths, log_lines).
    """
    import hashlib
    import time

    params = params or {}
    start_gcode, end_gcode, timelapse_gcode, before_layer = _load_system_a1m_templates()
    orig_start, orig_end, orig_tl = start_gcode, end_gcode, timelapse_gcode
    layer_injections: List[str] = []
    machine_ov: Dict[str, Any] = {}
    log: List[str] = []

    for pid in preset_ids:
        if pid == "daily_driver_start":
            start_gcode, notes = _apply_daily_driver_start(start_gcode)
            log.extend([f"[Codzienny Start] {n}" for n in notes])
        elif pid == "turbo_start_ams":
            start_gcode, notes = _apply_turbo_start_ams(start_gcode)
            log.extend([f"[Turbo Start AMS] {n}" for n in notes])
        elif pid == "parallel_preheat":
            start_gcode, notes = _apply_parallel_preheat(start_gcode)
            log.extend([f"[Grzanie Równoległe] {n}" for n in notes])
        elif pid == "force_full_calibration":
            start_gcode, notes = _apply_force_full_calibration(start_gcode)
            log.extend([f"[Pełna Kalibracja] {n}" for n in notes])
        elif pid == "short_prime_line":
            start_gcode, notes = _apply_short_prime_line(start_gcode)
            log.extend([f"[Krótka Prime Line] {n}" for n in notes])
        elif pid == "z_offset_plus_002":
            start_gcode, notes = _apply_z_offset_delta(start_gcode, +0.02)
            log.extend([f"[Z-Offset +0.02] {n}" for n in notes])
        elif pid == "z_offset_minus_002":
            start_gcode, notes = _apply_z_offset_delta(start_gcode, -0.02)
            log.extend([f"[Z-Offset -0.02] {n}" for n in notes])
        elif pid == "ultra_start_no_ams":
            start_gcode = ULTRA_START_GCODE_NO_AMS
            log.append("[Ultra Start] Zastąpiono start G-code ekspresowym (bez AMS)")
        elif pid == "half_flush_poop":
            start_gcode, notes = _apply_half_flush(start_gcode)
            log.extend([f"[Poop Saver] {n}" for n in notes])
        elif pid == "bed_heat_soak_2min":
            start_gcode, notes = _apply_bed_heat_soak(start_gcode, 120)
            log.extend([f"[Heat Soak 2 min] {n}" for n in notes])
        elif pid == "disable_vibration_sweep":
            start_gcode, notes = _apply_disable_vibration_sweep(start_gcode)
            log.extend([f"[Wibracje OFF] {n}" for n in notes])
        elif pid == "disable_flow_calibration":
            start_gcode, notes = _apply_disable_flow_cal(start_gcode)
            log.extend([f"[Flow Cal OFF] {n}" for n in notes])
        elif pid == "disable_bed_leveling":
            start_gcode, notes = _apply_disable_abl(start_gcode)
            log.extend([f"[ABL OFF] {n}" for n in notes])
        elif pid == "skip_nozzle_wipe":
            start_gcode, notes = _apply_skip_nozzle_wipe(start_gcode)
            log.extend([f"[Skip Wipe] {n}" for n in notes])
        elif pid == "no_prime_line":
            start_gcode, notes = _apply_no_prime_line(start_gcode)
            log.extend([f"[No Prime Line] {n}" for n in notes])
        elif pid == "mute_sounds":
            start_gcode, c1 = _mute_m1006(start_gcode)
            end_gcode, c2 = _mute_m1006(end_gcode)
            log.append(f"[Mute] Usunięto {c1 + c2} linii M1006")
        elif pid == "mute_start_sound_only":
            start_gcode, c1 = _mute_m1006(start_gcode)
            log.append(f"[Mute Start] Usunięto {c1} linii M1006")
        elif pid == "mute_end_sound_only":
            end_gcode, c2 = _mute_m1006(end_gcode)
            log.append(f"[Mute Koniec] Usunięto {c2} linii M1006")
        elif pid == "disable_tangle_detect":
            start_gcode, notes = _apply_disable_tangle(start_gcode)
            log.extend([f"[Tangle OFF] {n}" for n in notes])
        elif pid == "disable_plate_detect":
            start_gcode, notes = _apply_disable_plate_detect(start_gcode)
            log.extend([f"[Plate Check OFF] {n}" for n in notes])
        elif pid == "disable_clump_detect":
            timelapse_gcode, notes = _apply_disable_clump_detect(timelapse_gcode)
            log.extend([f"[Clump Check OFF] {n}" for n in notes])
        elif pid == "disable_timelapse":
            timelapse_gcode = ""
            log.append("[Timelapse OFF] Wyczyszczono time_lapse_gcode")
        elif pid == "disable_spaghetti_detect":
            layer_injections.append("{if layer_num == 0}\nM981 S0 ; (Preset) spaghetti detector off\n{endif}")
            log.append("[Spaghetti OFF] Wstrzyknięto M981 S0 na 1. warstwie")
        elif pid == "disable_logo_lamp":
            start_gcode, notes = _apply_disable_logo_lamp(start_gcode)
            log.extend([f"[Lampka OFF] {n}" for n in notes])
        elif pid == "disable_pei_z_offset":
            start_gcode, notes = _apply_disable_pei_z_offset(start_gcode)
            log.extend([f"[PEI Offset OFF] {n}" for n in notes])
        elif pid == "disable_motor_noise_cancel":
            start_gcode, notes = _apply_disable_motor_noise_cancel(start_gcode)
            log.extend([f"[Noise Cancel OFF] {n}" for n in notes])
        elif pid == "disable_ams_unload_end":
            end_gcode, notes = _apply_disable_ams_unload_end(end_gcode)
            log.extend([f"[Bez cofania AMS] {n}" for n in notes])
        elif pid == "keep_bed_warm":
            if "auto_eject_cool" in preset_ids or "cool_park_center_mqtt" in preset_ids or any(p in preset_ids for p in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown")):
                log.append("[Ciepły stół] Pominięto — konflikt z aktywnym chłodzeniem lub Auto-Eject")
            else:
                end_gcode, notes = _apply_keep_bed_warm(end_gcode, 55)
                log.extend([f"[Ciepły stół] {n}" for n in notes])
        elif pid == "present_print":
            if "cool_park_center_mqtt" in preset_ids and "auto_eject_cool" not in preset_ids:
                log.append("[Prezentacja] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
            elif "end_showcase_pose" in preset_ids:
                log.append("[Prezentacja] Pominięto — zastąpiono przez Poza Foto (end_showcase_pose)")
            else:
                end_gcode, notes = _apply_present_print(end_gcode, base_printer="Bambu Lab A1 mini 0.4 nozzle")
                log.extend([f"[Prezentacja] {n}" for n in notes])
        elif pid == "auto_eject_cool":
            pass  # Deferred until AFTER unified post-print cooling!
        elif pid == "anti_ooze_clean_tip":
            end_gcode, notes = _apply_anti_ooze_clean_tip(end_gcode, base_printer="Bambu Lab A1 mini 0.4 nozzle")
            log.extend([f"[Anty-nitka] {n}" for n in notes])
        elif pid in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown", "cool_park_center_mqtt"):
            pass  # Unified after loop!
        elif pid == "end_lamp_blink_signal":
            end_gcode, notes = _apply_end_lamp_blink(end_gcode, 3)
            log.extend([f"[Mruganie Lampką] {n}" for n in notes])
        elif pid == "end_showcase_pose":
            if "cool_park_center_mqtt" in preset_ids and "auto_eject_cool" not in preset_ids:
                log.append("[Poza Foto] Pominięto — głowica zostaje nad środkiem stołu dla chłodzenia LAN MQTT")
            else:
                end_gcode, notes = _apply_end_showcase_pose(end_gcode, base_printer="Bambu Lab A1 mini 0.4 nozzle")
                log.extend([f"[Poza Foto] {n}" for n in notes])
        elif pid in MELODY_PRESET_MAP:
            end_gcode, note = _replace_melody(end_gcode, MELODY_PRESET_MAP[pid])
            log.append(f"[Melodia] {note}")
        elif pid == "sport_mode_124":
            layer_injections.append("{if layer_num == 1}\nM220 S124 ; (Preset) Sport 124%\n{endif}")
            log.append("[Sport 124%] M220 S124 od 2. warstwy")
        elif pid == "night_silent_mode":
            start_gcode, c1 = _mute_m1006(start_gcode)
            end_gcode, c2 = _mute_m1006(end_gcode)
            layer_injections.append("{if layer_num == 1}\nM220 S50 ; (Preset) Night Silent 50%\nM204 S4000\n{endif}")
            log.append(f"[Tryb Nocny] M220 S50 + wyciszono {c1 + c2} M1006")
        elif pid in ZHOP_PRESET_IDS:
            zm_ov, _, _, z_log = _resolve_zhop_preset(pid, params)
            machine_ov.update(zm_ov)
            log.append(z_log)
        elif pid == "plate_3rdparty_peo":
            start_gcode, notes = _apply_disable_plate_detect(start_gcode)
            log.extend([f"[Płyta Zamiennik PEO/PEY] {n}" for n in notes])
        elif pid in ("plate_textured_pei", "plate_smooth_pei", "plate_supertack", "plate_cool"):
            log.append(f"[Płyta {pid}] Płyta robocza wybierana jest per projekt .3mf (profil drukarki zachowuje auto Z-offset dla Textured PEI)")
        else:
            p = PRESET_BY_ID.get(pid)
            if p:
                log.append(f"[{p.name}] Pominięto (dotyczy procesu/filamentu, nie profilu drukarki)")

    has_cool = any(p in preset_ids for p in ("wait_bed_cool_39", "post_print_fan_cool_90s", "slow_anneal_cooldown"))
    has_live_cool = ("cool_park_center_mqtt" in preset_ids) and ("auto_eject_cool" not in preset_ids)
    if has_cool and not has_live_cool:
        end_gcode, cnotes = _apply_unified_post_cooling(
            end_gcode,
            wait_bed_temp=39 if "wait_bed_cool_39" in preset_ids else None,
            turbo_fan_sec=90 if "post_print_fan_cool_90s" in preset_ids else 0,
            slow_anneal="slow_anneal_cooldown" in preset_ids,
            base_printer="Bambu Lab A1 mini 0.4 nozzle",
        )
        log.extend([f"[Chłodzenie] {n}" for n in cnotes])
    elif has_cool and has_live_cool:
        if "slow_anneal_cooldown" in preset_ids:
            anneal_block = (
                "\n; (Preset) Anti-Warp 55C Hold (2 min) before Live MQTT Cooling Sweep\n"
                "M400\nM104 S0\nM106 P1 S0\nM140 S55\nG4 S120\nM140 S0\n"
            )
            end_gcode = _inject_before_finish_sound_or_m18(end_gcode, anneal_block)
            log.append("[Chłodzenie] Anti-Warp 55°C (2 min) przed omiataniem LAN MQTT")
        log.append("[Chłodzenie] Pominięto czasowe chłodzenie G-code — zastąpione przez LIVE omiatanie LAN MQTT")

    if "cool_park_center_mqtt" in preset_ids and "auto_eject_cool" not in preset_ids:
        end_gcode, cnotes = _apply_cool_park_center(
            end_gcode,
            is_raw_gcode=False,
            base_printer="Bambu Lab A1 mini 0.4 nozzle",
        )
        log.extend([f"[Chłodzenie LAN MQTT] {n}" for n in cnotes])
    elif "cool_park_center_mqtt" in preset_ids and "auto_eject_cool" in preset_ids:
        log.append("[Chłodzenie LAN MQTT] Pominięto parkowanie na środku — konflikt z Auto-Eject")

    if "auto_eject_cool" in preset_ids:
        prior_cool = _estimate_preset_cooling_seconds(preset_ids) if has_cool else 0
        end_gcode, notes = _apply_auto_eject(
            end_gcode,
            is_raw_gcode=False,
            base_printer="Bambu Lab A1 mini 0.4 nozzle",
            prior_cool_sec=prior_cool,
        )
        log.extend([f"[Auto-Eject] {n}" for n in notes])

    end_gcode = _sanitize_end_gcode(end_gcode, base_printer="Bambu Lab A1 mini 0.4 nozzle")
    profile_data: Dict[str, Any] = {
        "from": "User",
        "inherits": "Bambu Lab A1 mini 0.4 nozzle",
        "is_custom_defined": "0",
        "name": profile_name,
        "printer_settings_id": profile_name,
        "version": _detect_bambu_preset_version(),
    }
    if machine_ov:
        profile_data.update(machine_ov)
    if start_gcode != orig_start:
        profile_data["machine_start_gcode"] = start_gcode
    if end_gcode != orig_end:
        profile_data["machine_end_gcode"] = end_gcode
    if timelapse_gcode != orig_tl:
        profile_data["time_lapse_gcode"] = timelapse_gcode
    if layer_injections:
        profile_data["before_layer_change_gcode"] = "\n".join(layer_injections) + "\n"

    # Find all Bambu Studio user folders (logged-in numeric IDs + default)
    targets = [(udir / "machine", uid) for udir, uid in _get_all_bambu_user_dirs()]
    if not targets:
        raise FileNotFoundError("Nie znaleziono katalogu użytkownika Bambu Studio.")

    now = int(time.time())
    safe_fname = _sanitize_profile_filename(profile_name)
    saved_paths: List[str] = []

    for mdir, uid in targets:
        mdir.mkdir(parents=True, exist_ok=True)
        jpath = mdir / f"{safe_fname}.json"
        ipath = mdir / f"{safe_fname}.info"
        jpath.write_text(json.dumps(profile_data, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_bambu_info_file(ipath, uid, "GM020", now)
        saved_paths.append(str(jpath))

    return saved_paths, log


# ---------------------------------------------------------------------------
# Bambu Lab A1 / A1 mini M1006 Melody Library (loaded from melodies.py)
# ---------------------------------------------------------------------------

from .melodies import MELODY_SPECS, get_melodies_dict, preview_melody_async

MELODIES: Dict[str, Tuple[str, str]] = get_melodies_dict()
MELODY_PRESET_MAP: Dict[str, str] = {f"melody_{k}": k for k in MELODIES}


def _replace_melody(gcode_block: str, melody_key: str, volume_pct: int = 100) -> Tuple[str, str]:
    """Replaces existing M1006 sound block in End G-code with chosen melody cleanly without duplicating finish headers."""
    from .melodies import scale_m1006_volume
    label, body = MELODIES[melody_key]
    vp = max(5, min(100, int(volume_pct)))
    if vp < 100:
        body = scale_m1006_volume(body, vp)
    cleaned, _ = _mute_m1006(gcode_block)
    # Remove any previously injected custom melody block
    cleaned = re.sub(r"\n?;\s*\(Preset\)\s*Custom melody:[^\n]*\n(?:(?:M17|M400|M1006)[^\n]*\n)*", "\n", cleaned)
    # Collapse duplicate empty ';=====printer finish  sound=========' blocks
    cleaned = re.sub(r"(?:;\s*=+printer finish\s+sound=+\s*\n(?:\s*(?:M17|M400\s+S1)\s*\n)*)+", "", cleaned)
    block = f"\n; (Preset) Custom melody: {melody_key}\n{body}"
    if re.search(r"^\s*M18\b", cleaned, flags=re.M):
        out = re.sub(r"(?=^\s*M18\b)", block, cleaned, count=1, flags=re.M)
    else:
        out = cleaned.rstrip() + "\n" + block
    return out, f"Ustawiono melodię końcową: {label} ({vp}%)"


def _replace_start_melody(start_gcode: str, melody_key: str, volume_pct: int = 100) -> Tuple[str, str]:
    """Replaces the factory start printer sound in Start G-code in-place with a chosen M1006 Jukebox melody."""
    from .melodies import scale_m1006_volume
    label, body = MELODIES[melody_key]
    vp = max(5, min(100, int(volume_pct)))
    if vp < 100:
        body = scale_m1006_volume(body, vp)
    cleaned, _ = _mute_m1006(start_gcode)
    cleaned = re.sub(r"\n?;\s*\(Preset\)\s*Custom start melody:[^\n]*\n(?:(?:M17|M400|M1006)[^\n]*\n)*", "\n", cleaned)
    block = f"; (Preset) Custom start melody: {melody_key}\n{body}"
    m = re.search(r";\s*=+\s*start printer sound[^\n]*\n(?:\s*(?:M17|M400\s+S1)\s*\n)*", cleaned, flags=re.I)
    if m:
        out = cleaned[:m.start()] + block + cleaned[m.end():]
    else:
        out = block + "\n" + cleaned
    return out, f"Ustawiono melodię startową: {label} ({vp}%)"


def _write_bambu_info_file(info_path: Path, uid: str, base_id: str, now: int) -> None:
    """
    Safely writes a Bambu Studio .info sidecar file:
    - If an existing cloud-synced setting_id exists, preserves setting_id and sets sync_info = update
      (with updated_time bumped above previous value) so Bambu Cloud NEVER reverts your edits!
    - If brand new (no setting_id), sets sync_info = create with empty setting_id.
    """
    cur = _parse_info_file(info_path) if info_path.exists() else {}
    prev_sid = cur.get("setting_id", "").strip()
    try:
        prev_time = int(cur.get("updated_time", "0") or "0")
    except ValueError:
        prev_time = 0
    ts = max(now, prev_time + 5)
    if prev_sid:
        sync_state = "update"
        sid = prev_sid
    else:
        sync_state = "create"
        sid = ""
    info_path.write_text(
        f"sync_info = {sync_state}\nuser_id = {uid}\nsetting_id = {sid}\nbase_id = {base_id}\nupdated_time = {ts}\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# X-Ray Analyzer & Comparator (.3mf / .gcode)
# ---------------------------------------------------------------------------

def analyze_file(file_path: str, price_per_kg_pln: float = 60.0) -> Dict[str, Any]:
    """Performs a comprehensive safety, cost, flow, and settings X-ray on a .3mf or .gcode."""
    p = Path(file_path)
    if not p.is_file():
        return {"ok": False, "error": "Plik nie istnieje"}

    ext = p.suffix.lower()
    info: Dict[str, Any] = {
        "ok": True,
        "file_name": p.name,
        "file_type": ext,
        "printer": "?",
        "filament": "?",
        "build_plate": "?",
        "layer_height": "?",
        "wall_loops": "?",
        "infill": "?",
        "nozzle_temp": "?",
        "bed_temp": "?",
        "max_vol_flow": 0.0,
        "flow_status": "unknown",  # safe, warn, danger
        "flow_msg": "Brak danych",
        "model_time": "Brak (niepocięty)",
        "total_time": "Brak (niepocięty)",
        "layers": 0,
        "weight_g": 0.0,
        "length_m": 0.0,
        "cost_pln": 0.0,
        "modifiers_count": 0,
        "ams_load_ok": False,
        "mesh_ok": False,
        "m622_balanced": True,
        "has_timelapse": False,
        "has_clump_check": False,
        "has_sounds": False,
        "warnings": [],
    }

    start_g = ""
    end_g = ""
    tl_g = ""
    gcode_hdr = ""

    if ext == ".3mf":
        try:
            with zipfile.ZipFile(file_path, "r") as z:
                names = z.namelist()
                if "Metadata/project_settings.config" in names:
                    cfg = json.loads(
                        _read_zip_member_capped(z, "Metadata/project_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="ignore")
                    )
                    if not isinstance(cfg, dict):
                        cfg = {}
                    info["printer"] = cfg.get("printer_settings_id", "?")
                    f_ids = cfg.get("filament_settings_id", ["?"])
                    info["filament"] = str(f_ids[0]) if (isinstance(f_ids, list) and f_ids) else (str(f_ids) if f_ids else "?")
                    info["build_plate"] = cfg.get("curr_bed_type", "?")
                    info["layer_height"] = f"{cfg.get('layer_height', '?')} mm"
                    info["wall_loops"] = str(cfg.get("wall_loops", "?"))
                    info["infill"] = f"{cfg.get('sparse_infill_density', '?')} ({cfg.get('sparse_infill_pattern', '?')})"
                    nt = cfg.get("nozzle_temperature", ["?"])
                    nt0 = nt[0] if (isinstance(nt, list) and nt) else (nt if not isinstance(nt, list) else "?")
                    info["nozzle_temp"] = f"{nt0}°C"
                    plate_temp_key_map = {
                        "Textured PEI Plate": "textured_plate_temp",
                        "High Temp Plate": "hot_plate_temp",
                        "Supertack Plate": "supertack_plate_temp",
                        "Cool Plate": "cool_plate_temp",
                        "Engineering Plate": "eng_plate_temp",
                    }
                    bt_key = plate_temp_key_map.get(info["build_plate"], "textured_plate_temp")
                    bt = cfg.get(bt_key) or cfg.get("textured_plate_temp", ["?"])
                    bt0 = bt[0] if (isinstance(bt, list) and bt) else (bt if not isinstance(bt, list) else "?")
                    info["bed_temp"] = f"{bt0}°C"
                    try:
                        pr_str = str(info.get("printer") or "")
                        bed_limit = float(_get_printer_thermal_caps(pr_str)["bed_max"])
                        if float(bt0) > (bed_limit - 5.0):
                            info["warnings"].append(f"Wysoka temperatura stołu ({bt0}°C)! Limit dla tej drukarki to {int(bed_limit)}°C — zachowaj zapas!")
                    except (ValueError, TypeError):
                        pass
                    mv = cfg.get("filament_max_volumetric_speed", ["0"])
                    mv0 = mv[0] if (isinstance(mv, list) and mv) else (mv if not isinstance(mv, list) else "0")
                    try:
                        info["max_vol_flow"] = float(mv0)
                    except (ValueError, TypeError):
                        info["max_vol_flow"] = 0.0
                    start_g = str(cfg.get("machine_start_gcode") or "")
                    end_g = str(cfg.get("machine_end_gcode") or "")
                    tl_g = str(cfg.get("time_lapse_gcode") or "")

                if "Metadata/model_settings.config" in names:
                    ms = _read_zip_member_capped(z, "Metadata/model_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="ignore")
                    info["modifiers_count"] = len(re.findall(r'subtype="modifier_part"', ms))

                plate_gcodes = sorted(n for n in names if re.match(r"^Metadata/plate_\d+\.gcode$", n))
                if plate_gcodes:
                    with z.open(plate_gcodes[0]) as gf:
                        gcode_hdr = gf.read(3000).decode("utf-8", errors="ignore")
                elif "Metadata/slice_info.config" in names:
                    si = _read_zip_member_capped(z, "Metadata/slice_info.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="ignore")
                    mp = re.search(r'key="prediction" value="(\d+)"', si)
                    mw = re.search(r'key="weight" value="([0-9.]+)"', si)
                    if mp:
                        sec = int(mp.group(1))
                        info["total_time"] = f"{sec // 60}m {sec % 60}s"
                    if mw:
                        info["weight_g"] = float(mw.group(1))
        except (zipfile.BadZipFile, json.JSONDecodeError, OSError) as exc:
            return {"ok": False, "error": f"Nieprawidłowy lub uszkodzony plik .3mf: {exc}"}
    else:
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            return {"ok": False, "error": f"Nie udało się odczytać pliku: {exc}"}
        gcode_hdr = txt[:4000]
        cfg_pos = txt.find("; CONFIG_BLOCK_START")
        exec_txt = txt[:cfg_pos] if cfg_pos != -1 else txt
        ms_end = exec_txt.find("; MACHINE_START_GCODE_END")
        if ms_end == -1:
            ms_end = exec_txt.find("MACHINE_START_GCODE_END")
        start_g = exec_txt[:ms_end] if ms_end != -1 else exec_txt[:12000]
        me_start = exec_txt.rfind("MACHINE_END_GCODE_START")
        end_g = exec_txt[me_start:] if me_start != -1 else exec_txt[-4000:]
        tl_g = exec_txt
        mv = re.search(r"^; filament_max_volumetric_speed = ([0-9.]+)", txt, flags=re.M)
        if mv:
            try:
                info["max_vol_flow"] = float(mv.group(1))
            except ValueError:
                pass
        lh = re.search(r"^; layer_height = ([0-9.]+)", txt, flags=re.M)
        if lh:
            info["layer_height"] = f"{lh.group(1)} mm"
        pr = re.search(r"^; printer_settings_id = (.+)$", txt, flags=re.M)
        if pr:
            info["printer"] = pr.group(1).strip()

    if gcode_hdr:
        mt = re.search(r"model printing time:\s*([^;]+);\s*total estimated time:\s*([^\r\n]+)", gcode_hdr)
        if mt:
            info["model_time"] = mt.group(1).strip()
            info["total_time"] = mt.group(2).strip()
        ml = re.search(r"total layer number:\s*(\d+)", gcode_hdr)
        if ml:
            info["layers"] = int(ml.group(1))
        mw = re.search(r"total filament weight \[g\]\s*:\s*([^\r\n]+)", gcode_hdr)
        if mw:
            info["weight_g"] = round(_sum_gcode_floats(mw.group(1)), 2)
        mlen = re.search(r"total filament length \[mm\]\s*:\s*([^\r\n]+)", gcode_hdr)
        if mlen:
            info["length_m"] = round(_sum_gcode_floats(mlen.group(1)) / 1000.0, 2)

    info["cost_pln"] = round((info["weight_g"] / 1000.0) * price_per_kg_pln, 2)

    # Volumetric flow clog risk rating (scaled by nozzle diameter when detectable)
    vf = info["max_vol_flow"]
    pr_str = str(info.get("printer") or "").lower()
    if "0.2" in pr_str:
        vf_safe, vf_warn = 4.5, 6.0
    elif "0.6" in pr_str:
        vf_safe, vf_warn = 28.0, 34.0
    elif "0.8" in pr_str:
        vf_safe, vf_warn = 30.0, 38.0
    else:
        vf_safe, vf_warn = 24.0, 28.5
    if vf <= 0:
        info["flow_status"] = "unknown"
        info["flow_msg"] = "Nieznany limit przepływu"
    elif vf <= vf_safe:
        info["flow_status"] = "safe"
        info["flow_msg"] = f"🟢 Bezpieczny ({vf:.1f} mm³/s — zero ryzyka zatkania)"
    elif vf <= vf_warn:
        info["flow_status"] = "warn"
        info["flow_msg"] = f"🟡 Wysoki / Sport ({vf:.1f} mm³/s — wymaga wyższej temperatury)"
    else:
        info["flow_status"] = "danger"
        info["flow_msg"] = f"🔴 RYZYKO ZATKANIA EKSTRUDERA ({vf:.1f} mm³/s > {vf_warn:g} mm³/s!)"
        info["warnings"].append(f"Niebezpiecznie wysoki max_volumetric_speed: {vf} mm³/s (zalecane ≤{vf_safe:g}–{vf_warn:g})")

    # G-code & AMS checks
    m620 = len(re.findall(r"^\s*M620\s+S", start_g, flags=re.M))
    m621 = len(re.findall(r"^\s*M621\s+S", start_g, flags=re.M))
    m622 = len(re.findall(r"^\s*M622\s+[JS]", start_g, flags=re.M))
    m623 = len(re.findall(r"^\s*M623\b", start_g, flags=re.M))
    info["ams_load_ok"] = m620 >= 1 and m620 == m621
    info["mesh_ok"] = "G29.2 S1" in start_g
    info["m622_balanced"] = (m620 == m621) and (m622 == m623)
    info["has_timelapse"] = "timelapse_record_flag" in tl_g
    info["has_clump_check"] = "G39.3" in tl_g
    info["has_sounds"] = ("M1006" in start_g) or ("M1006" in end_g)

    if not info["ams_load_ok"]:
        info["warnings"].append("Brak ładowania AMS (M620/M621) w start G-code!")
    if not info["mesh_ok"]:
        info["warnings"].append("Brak włączenia siatki stołu (G29.2 S1)!")
    if not info["m622_balanced"]:
        info["warnings"].append("Niezbalansowane bloki M620/M621 lub M622/M623!")
    if re.search(r"^\s*M190\s+R\d+", start_g + "\n" + end_g, flags=re.M):
        info["warnings"].append("Wykryto komendę M190 R — na firmware A1 mini wywołuje fałszywy błąd 'Temperature of the heated bed exceeds the limit' (HMS 0300-0100-0003-0008)! Usuń ją w Kreatorze G-code.")
    if info["modifiers_count"] > 0:
        info["warnings"].append(f"Plik zawiera {info['modifiers_count']} ukrytych brył-modyfikatorów (mogą spowalniać druk)")

    return info


def compare_3mf_files(path_a: str, path_b: str) -> List[Tuple[str, str, str]]:
    """Returns list of (key, val_a, val_b) differences between two .3mf project configs."""
    def _load(path: str) -> Dict[str, Any]:
        with zipfile.ZipFile(path, "r") as z:
            if "Metadata/project_settings.config" not in z.namelist():
                raise ValueError(f"Plik '{Path(path).name}' nie zawiera Metadata/project_settings.config (nie jest projektem Bambu Studio).")
            parsed = json.loads(
                _read_zip_member_capped(z, "Metadata/project_settings.config", _MAX_ZIP_META_BYTES).decode("utf-8", errors="ignore")
            )
            if not isinstance(parsed, dict):
                raise ValueError(f"Plik '{Path(path).name}' ma uszkodzony Metadata/project_settings.config.")
            return parsed

    ca, cb = _load(path_a), _load(path_b)
    diffs: List[Tuple[str, str, str]] = []
    skip = {"different_settings_to_system", "flush_volumes_matrix", "flush_volumes_vector"}
    for k in sorted(set(ca.keys()) | set(cb.keys())):
        if k in skip:
            continue
        va, vb = ca.get(k), cb.get(k)
        if va != vb:
            if "gcode" in k:
                sa = "<brak>" if va is None else f"<G-code {len(str(va))} znaków>"
                sb = "<brak>" if vb is None else f"<G-code {len(str(vb))} znaków>"
            else:
                sa = "<brak>" if va is None else str(va)[:60]
                sb = "<brak>" if vb is None else str(vb)[:60]
            diffs.append((k, sa, sb))
    return diffs


# ---------------------------------------------------------------------------
# Temp Tower G-code Injector
# ---------------------------------------------------------------------------

def inject_temp_tower(
    input_path: str,
    output_path: str,
    start_temp: int = 230,
    end_temp: int = 195,
    step_temp: int = 5,
    step_mm: float = 5.0,
    base_height_mm: float = 1.0,
) -> List[str]:
    """Injects automatic Z-height temperature stepping (M104 S...) into a .3mf or .gcode."""
    if not isinstance(step_mm, (int, float)) or step_mm <= 0:
        raise ValueError("Wysokość segmentu (step_mm) musi być większa od 0.")
    if not isinstance(base_height_mm, (int, float)) or base_height_mm < 0:
        raise ValueError("Wysokość podstawy (base_height_mm) nie może być ujemna.")
    step_temp = abs(step_temp) or 5
    direction = -1 if end_temp < start_temp else 1
    temps = list(range(start_temp, end_temp + direction, direction * step_temp))
    if not temps:
        temps = [start_temp]

    # Build Bambu Studio conditional expression for before_layer_change_gcode
    lines = ["; (TempTower) Automatic temperature steps by Z height"]
    for idx, t in enumerate(temps):
        z_lo = base_height_mm + idx * step_mm
        z_hi = z_lo + step_mm
        cond = f"layer_z >= {z_lo:.2f} && layer_z < {z_hi:.2f}" if idx < len(temps) - 1 else f"layer_z >= {z_lo:.2f}"
        kw = "if" if idx == 0 else "elsif"
        lines.append(f"{{{kw} {cond}}}\nM104 S{t} ; TempTower step {idx + 1} ({t}C)")
    lines.append("{endif}\n")
    snippet = "\n".join(lines)

    ext = Path(input_path).suffix.lower()
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if ext == ".3mf":
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_tt_", suffix=".3mf", dir=str(out_p.parent))
        os.close(tmp_fd)
        try:
            with zipfile.ZipFile(input_path, "r") as zin:
                if "Metadata/project_settings.config" not in zin.namelist():
                    raise ValueError("Plik .3mf nie zawiera Metadata/project_settings.config (nie jest projektem Bambu Studio).")
                new_before_layer: Optional[str] = None
                with zipfile.ZipFile(tmp_name, "w", zipfile.ZIP_DEFLATED) as zout:
                    for item in zin.infolist():
                        # Strip stale pre-sliced G-code & slice_info so Bambu Studio re-slices with the injected Temp Tower
                        if (
                            re.match(r"Metadata/plate_\d+\.gcode(\.md5)?$", item.filename)
                            or item.filename == "Metadata/slice_info.config"
                        ):
                            continue
                        lim = _MAX_ZIP_META_BYTES if item.filename.startswith("Metadata/") else _MAX_ZIP_MEMBER_BYTES
                        data = _read_zip_member_capped(zin, item, lim)
                        if item.filename == "Metadata/project_settings.config":
                            cfg = json.loads(data.decode("utf-8"))
                            prev = str(cfg.get("before_layer_change_gcode") or "")
                            # Strip any previously injected TempTower block before re-injecting
                            prev = re.sub(
                                r"\n?;\s*\(TempTower\)[^\n]*\n.*?\{endif\}\s*\n?",
                                "\n",
                                prev,
                                flags=re.S,
                            )
                            new_before_layer = (prev.rstrip() + "\n" if prev.strip() else "") + snippet
                            cfg["before_layer_change_gcode"] = new_before_layer
                            nt = cfg.get("nozzle_temperature", [str(start_temp)])
                            n_fil = max(1, len(nt) if isinstance(nt, list) else 1)
                            cfg["nozzle_temperature"] = [str(start_temp)] * n_fil
                            cfg["nozzle_temperature_initial_layer"] = [str(start_temp)] * n_fil
                            diffs = cfg.get("different_settings_to_system", [])
                            if isinstance(diffs, list) and len(diffs) >= 3:
                                for idx in range(1, len(diffs) - 1):
                                    diffs[idx] = _merge_diff_list(diffs[idx], ["nozzle_temperature", "nozzle_temperature_initial_layer"])
                                diffs[-1] = _merge_diff_list(diffs[-1], ["before_layer_change_gcode"])
                                cfg["different_settings_to_system"] = diffs
                            data = json.dumps(cfg, indent=4).encode("utf-8")
                        elif re.match(r"Metadata/plate_\d+\.json$", item.filename):
                            try:
                                pj = json.loads(data.decode("utf-8"))
                                if "gcode_file" in pj:
                                    pj["gcode_file"] = ""
                                data = json.dumps(pj).encode("utf-8")
                            except Exception:
                                pass
                        elif re.match(r"Metadata/filament_settings_\d+\.config$", item.filename):
                            try:
                                fcfg = json.loads(data.decode("utf-8"))
                                fcfg["nozzle_temperature"] = [str(start_temp)]
                                fcfg["nozzle_temperature_initial_layer"] = [str(start_temp)]
                                data = json.dumps(fcfg, indent=4).encode("utf-8")
                            except Exception:
                                pass
                        elif re.match(r"Metadata/machine_settings_\d+\.config$", item.filename):
                            try:
                                mcfg = json.loads(data.decode("utf-8"))
                                prev_m = str(mcfg.get("before_layer_change_gcode") or "")
                                prev_m = re.sub(
                                    r"\n?;\s*\(TempTower\)[^\n]*\n.*?\{endif\}\s*\n?",
                                    "\n",
                                    prev_m,
                                    flags=re.S,
                                )
                                mcfg["before_layer_change_gcode"] = (
                                    new_before_layer if new_before_layer is not None else ((prev_m.rstrip() + "\n" if prev_m.strip() else "") + snippet)
                                )
                                data = json.dumps(mcfg, indent=4).encode("utf-8")
                            except Exception:
                                pass
                        zout.writestr(item, data)
            os.replace(tmp_name, str(out_p))
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return [
            f"Wstrzyknięto Wieżę Temperatur ({len(temps)} progów): {' → '.join(str(t) + '°C' for t in temps)}",
            f"Zmiana co {step_mm:.1f} mm od wysokości Z={base_height_mm:.1f} mm",
        ]
    else:
        # Raw .gcode: inject M104 S... right after "; Z_HEIGHT: <z>"
        txt = Path(input_path).read_text(encoding="utf-8", errors="ignore")
        cur_temp = None
        out_lines = []
        injected = 0
        for line in txt.splitlines(keepends=True):
            if "; (TempTower)" in line:
                continue
            out_lines.append(line)
            m = re.match(r"^;\s*Z_HEIGHT:\s*([0-9.]+)", line)
            if m:
                z = float(m.group(1))
                if z + 1e-6 >= base_height_mm:
                    idx = min(len(temps) - 1, max(0, int((z - base_height_mm + 1e-6) // step_mm)))
                    target_t = temps[idx]
                    if target_t != cur_temp:
                        cur_temp = target_t
                        out_lines.append(f"M104 S{target_t} ; (TempTower) Z={z:.2f} -> {target_t}C\n")
                        injected += 1
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_tt_", suffix=".gcode", dir=str(out_p.parent))
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                fh.write("".join(out_lines))
            os.replace(tmp_name, str(out_p))
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return [
            f"Wstrzyknięto {injected} zmian temperatury bezpośrednio w G-code ({start_temp}°C → {end_temp}°C co {step_mm} mm)"
        ]


# ---------------------------------------------------------------------------
# Bambu Studio User Profile Manager & BambuSpool Duplicate Cleaner
# ---------------------------------------------------------------------------

def _get_active_bambu_user_dir() -> Optional[Path]:
    bs_root = _get_bambu_studio_root()
    if bs_root is None:
        return None
    root = bs_root / "user"
    if root.exists():
        numeric = [d for d in root.iterdir() if d.is_dir() and d.name.isdigit()]
        if numeric:
            numeric.sort(key=lambda d: d.stat().st_mtime, reverse=True)
            return numeric[0]
    return root / "default"


def _get_all_bambu_user_dirs() -> List[Tuple[Path, str]]:
    bs_root = _get_bambu_studio_root()
    if bs_root is None:
        return []
    root = bs_root / "user"
    numeric: List[Tuple[Path, str]] = []
    default_entry: List[Tuple[Path, str]] = []
    if root.exists():
        for d in root.iterdir():
            if not d.is_dir():
                continue
            if d.name.isdigit():
                numeric.append((d, d.name))
            elif d.name == "default":
                default_entry.append((d, ""))
        numeric.sort(key=lambda pair: pair[0].stat().st_mtime, reverse=True)
    targets = numeric + default_entry
    return targets or [(root / "default", "")]


def _parse_info_file(info_path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not info_path.exists():
        return out
    for line in info_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _first_val(d: Dict[str, Any], key: str, default: str = "") -> str:
    val = d.get(key)
    if isinstance(val, list):
        return str(val[0]) if val else default
    return str(val) if val is not None else default


def list_user_bambu_profiles() -> Dict[str, List[Dict[str, Any]]]:
    """Lists user-created machine, filament, and process profiles in Bambu Studio with rich metadata."""
    result: Dict[str, List[Dict[str, Any]]] = {"machine": [], "filament": [], "process": []}
    udir = _get_active_bambu_user_dir()
    if udir is None:
        return result
    for kind in ("machine", "filament", "process"):
        kdir = udir / kind
        if not kdir.exists():
            continue
        for p in sorted(kdir.glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
                if not isinstance(d, dict):
                    continue
                info = _parse_info_file(p.with_suffix(".info"))
                name = d.get("name", p.stem)
                inherits = d.get("inherits", "?")
                sync_val = info.get("sync_info", "")
                if sync_val == "delete":
                    sync_label = "🗑️ Usuwany z chmury"
                elif sync_val == "update":
                    sync_label = "⏳ Zmiana (update)"
                elif sync_val == "create":
                    sync_label = "⏳ Nowy (create)"
                elif info.get("setting_id"):
                    sync_label = "☁️ Zsynchronizowany"
                else:
                    sync_label = "💾 Lokalny"
                is_spool = name.startswith(("BambuSpool #", "SpoolPilot #"))

                summary = ""
                risk = "normal"
                if kind == "filament":
                    nt = _first_val(d, "nozzle_temperature")
                    bt = _first_val(d, "textured_plate_temp")
                    vf = _first_val(d, "filament_max_volumetric_speed")
                    fr = _first_val(d, "filament_flow_ratio")
                    parts = []
                    if nt:
                        parts.append(f"{nt}°C")
                    if bt:
                        parts.append(f"stół {bt}°C")
                    if vf:
                        parts.append(f"{vf} mm³/s")
                    if fr:
                        parts.append(f"flow {fr}")
                    summary = " • ".join(parts) if parts else "Dziedziczy z bazy"
                    try:
                        vf_num = float(vf) if vf else 0.0
                        is_petg = "petg" in (name + " " + inherits).lower()
                        if is_petg:
                            risk = "danger" if vf_num > 23.5 else ("warn" if vf_num > 15.5 and "hf" not in (name + inherits).lower() else "safe")
                        else:
                            risk = "danger" if vf_num > 27.5 else ("warn" if vf_num > 24.5 else "safe")
                    except ValueError:
                        risk = "safe"
                elif kind == "machine":
                    sg = d.get("machine_start_gcode", "")
                    eg = d.get("machine_end_gcode", "")
                    mods = []
                    if sg:
                        ams = "✅ AMS" if ("M620 S" in sg and "M621 S" in sg) else "⚠️ Bez AMS"
                        mods.append(ams)
                        if "G29.2 S1" in sg:
                            mods.append("Siatka OK")
                    if eg:
                        if re.search(r"^\s*M190\s+R\d+", eg, flags=re.M):
                            mods.append("⚠️ BŁĄD M190 R!")
                        elif "Unified Post-Print Cooling" in eg:
                            mods.append("❄️ Chłodzenie OK")
                        else:
                            mods.append("Custom End")
                        if "Anti-Ooze Clean Tip" in eg:
                            mods.append("🧼 Anty-nitka")
                    if "time_lapse_gcode" in d:
                        mods.append("Custom TL")
                    if "before_layer_change_gcode" in d:
                        mods.append("Layer Hook")
                    bed_type = get_bambu_profile_bed_type(name)
                    if bed_type:
                        bed_short = {
                            "Textured PEI Plate": "🟩 Textured PEI",
                            "High Temp Plate": "🟨 Smooth/High Temp",
                            "Supertack Plate": "🟦 SuperTack",
                            "Cool Plate": "❄️ Cool Plate",
                        }.get(bed_type, f"📋 {bed_type}")
                        mods.insert(0, bed_short)
                    summary = " • ".join(mods) if mods else "Profil maszyny"
                    has_bad_m190r = bool(re.search(r"^\s*M190\s+R\d+", (sg + "\n" + eg), flags=re.M))
                    risk = "danger" if has_bad_m190r else ("warn" if (sg and "M620 S" not in sg) else "safe")
                else:
                    lh = _first_val(d, "layer_height")
                    wl = _first_val(d, "wall_loops")
                    inf = _first_val(d, "sparse_infill_density")
                    parts = [x for x in [f"warstwa {lh}" if lh else "", f"{wl} ścian" if wl else "", f"infill {inf}" if inf else ""] if x]
                    summary = " • ".join(parts) if parts else "Profil druku"

                result[kind].append({
                    "kind": kind,
                    "name": name,
                    "inherits": inherits,
                    "path": str(p),
                    "mtime": str(int(p.stat().st_mtime)),
                    "sync_status": sync_label,
                    "summary": summary,
                    "risk": risk,
                    "is_bambuspool": is_spool,
                    "data": d,
                    "info": info,
                })
            except Exception:
                continue
    return result


def is_bambu_studio_running() -> bool:
    """Returns True if Bambu Studio is currently running."""
    try:
        if os.name == "nt":
            r = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq bambu-studio.exe", "/NH"],
                capture_output=True, text=True, timeout=4, creationflags=0x08000000,
            )
            return "bambu-studio.exe" in (r.stdout or "").lower()
        r = subprocess.run(["pgrep", "-fi", "bambu-studio"], capture_output=True, text=True, timeout=4)
        return r.returncode == 0
    except Exception:
        return False


def close_bambu_studio(force: bool = False) -> bool:
    """Gracefully closes running Bambu Studio instances so config/profile edits are not overwritten."""
    import time as _t
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/IM", "bambu-studio.exe", "/T"],
                capture_output=True, text=True, timeout=6, creationflags=0x08000000,
            )
            for _ in range(15):
                if not is_bambu_studio_running():
                    return True
                _t.sleep(0.3)
            if force:
                subprocess.run(
                    ["taskkill", "/F", "/IM", "bambu-studio.exe", "/T"],
                    capture_output=True, text=True, timeout=6, creationflags=0x08000000,
                )
                _t.sleep(0.5)
            return not is_bambu_studio_running()
        subprocess.run(["pkill", "-fi", "bambu-studio"], capture_output=True, text=True, timeout=6)
        for _ in range(10):
            if not is_bambu_studio_running():
                return True
            _t.sleep(0.3)
        return not is_bambu_studio_running()
    except Exception:
        return False


BAMBU_BED_NAME_TO_ID: Dict[str, str] = {
    "Default Plate": "0",
    "Cool Plate": "1",
    "Engineering Plate": "2",
    "High Temp Plate": "3",
    "Textured PEI Plate": "4",
    "Supertack Plate": "5",
    "3D Effect Plate": "6",
}


def _bambu_conf_path() -> Optional[Path]:
    root = _get_bambu_studio_root()
    return (root / "BambuStudio.conf") if root is not None else None


def _read_bambu_conf() -> Optional[Dict[str, Any]]:
    """Parses BambuStudio.conf JSON (stripping trailing '# MD5 checksum ...' footer)."""
    conf = _bambu_conf_path()
    if conf is None or not conf.is_file():
        return None
    try:
        txt = conf.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        return None
    body = re.sub(r"\r?\n# MD5 checksum [0-9A-Fa-f]+\s*$", "", txt)
    try:
        parsed = json.loads(body)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _write_bambu_conf(data: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Writes BambuStudio.conf atomically with Bambu Studio's exact '# MD5 checksum <UPPER_MD5>' footer
    (computed over LF-normalized JSON without trailing newline).
    """
    conf = _bambu_conf_path()
    if conf is None or not conf.is_file():
        return False, "Nie znaleziono pliku BambuStudio.conf"
    try:
        bak = conf.with_suffix(".conf.bak")
        if not bak.exists():
            shutil.copy2(conf, bak)
        body = json.dumps(data, indent=4, ensure_ascii=False).replace("\r\n", "\n")
        md5_hex = hashlib.md5(body.encode("utf-8")).hexdigest().upper()
        out = f"{body}\n# MD5 checksum {md5_hex}\n"
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_bconf_", suffix=".conf", dir=str(conf.parent))
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(out)
            os.replace(tmp_name, str(conf))
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return True, "Zapisano BambuStudio.conf (MD5 OK)"
    except OSError as exc:
        return False, f"Błąd zapisu BambuStudio.conf: {exc}"


def get_bambu_cloud_sync_enabled() -> Optional[bool]:
    """Reads 'sync_user_preset' from BambuStudio.conf (True/False, or None if not found)."""
    data = _read_bambu_conf()
    if isinstance(data, dict):
        app_sec = data.get("app")
        if isinstance(app_sec, dict):
            val = app_sec.get("sync_user_preset")
            if isinstance(val, bool):
                return val
    conf = _bambu_conf_path()
    if conf is None or not conf.is_file():
        return None
    try:
        txt = conf.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        return None
    m = re.search(r'"sync_user_preset"\s*:\s*(true|false)', txt, flags=re.I)
    if not m:
        return None
    return m.group(1).lower() == "true"


def set_bambu_cloud_sync_enabled(enabled: bool) -> Tuple[bool, str]:
    """
    Toggles 'sync_user_preset' (Auto-sync user presets) in BambuStudio.conf and updates MD5 checksum.
    Bambu Studio must be closed first, otherwise it overwrites BambuStudio.conf on exit!
    """
    conf = _bambu_conf_path()
    if conf is None or not conf.is_file():
        return False, "Nie znaleziono pliku BambuStudio.conf"
    if is_bambu_studio_running():
        return False, "Bambu Studio jest obecnie otwarte! Zamknij Bambu Studio przed zmianą Auto-Sync (inaczej nadpisze ustawienie przy zamykaniu)."
    data = _read_bambu_conf()
    if data is None:
        return False, "Nie udało się odczytać struktury JSON z BambuStudio.conf"
    if not isinstance(data.get("app"), dict):
        data["app"] = {}
    data["app"]["sync_user_preset"] = bool(enabled)
    ok, msg = _write_bambu_conf(data)
    if not ok:
        return False, msg
    val = "true" if enabled else "false"
    return True, f"Ustawiono sync_user_preset = {val} w BambuStudio.conf!"


def get_bambu_profile_bed_type(profile_name: str) -> Optional[str]:
    """Reads the per-printer build plate saved in BambuStudio.conf -> user_bed_type_list."""
    data = _read_bambu_conf()
    if not data:
        return None
    bed_map = data.get("user_bed_type_list")
    if isinstance(bed_map, dict):
        val = bed_map.get(profile_name)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def set_bambu_profile_bed_type(
    profile_name: str,
    bambu_bed_name: str,
    also_set_global_if_active: bool = True,
) -> Tuple[bool, str]:
    """
    Syncs a printer profile's build plate into BambuStudio.conf ('user_bed_type_list' + 'curr_bed_type')
    with a valid Bambu Studio MD5 checksum.
    """
    if is_bambu_studio_running():
        return False, "Bambu Studio jest otwarte — zamknij je, aby płyta zapisała się w BambuStudio.conf"
    data = _read_bambu_conf()
    if data is None:
        return False, "Nie znaleziono lub nie udało się odczytać BambuStudio.conf"
    if not isinstance(data.get("app"), dict):
        data["app"] = {}
    app_sec = data["app"]
    app_sec["user_bed_type"] = True
    if not isinstance(data.get("user_bed_type_list"), dict):
        data["user_bed_type_list"] = {}
    bed_map = data["user_bed_type_list"]
    bed_map[profile_name] = bambu_bed_name
    if also_set_global_if_active:
        presets_sec = data.get("presets")
        active_machine = presets_sec.get("machine", "") if isinstance(presets_sec, dict) else ""
        if not active_machine or active_machine == profile_name:
            app_sec["curr_bed_type"] = BAMBU_BED_NAME_TO_ID.get(bambu_bed_name, "4")
    ok, msg = _write_bambu_conf(data)
    if not ok:
        return False, msg
    return True, f"Zsynchronizowano płytę '{bambu_bed_name}' dla '{profile_name}' w BambuStudio.conf"


def remove_bambu_profile_bed_type(profile_name: str) -> None:
    """Removes a deleted printer profile from BambuStudio.conf -> user_bed_type_list (if Bambu Studio is closed)."""
    if is_bambu_studio_running():
        return
    data = _read_bambu_conf()
    if not data:
        return
    bed_map = data.get("user_bed_type_list")
    if isinstance(bed_map, dict) and profile_name in bed_map:
        del bed_map[profile_name]
        _write_bambu_conf(data)


def _write_cloud_delete_tombstone(ip: Path, uid: str, now: int) -> bool:
    """Marks a cloud-synced .info file as sync_info=delete if it has a cloud setting_id. Returns True if tombstoned."""
    if not ip.exists():
        return False
    ci = _parse_info_file(ip)
    sid = ci.get("setting_id", "").strip()
    if not sid:
        return False
    bid = ci.get("base_id", "")
    try:
        prev_t = int(ci.get("updated_time", "0") or "0")
    except ValueError:
        prev_t = 0
    ts = max(now, prev_t + 10)
    eff_uid = uid or ci.get("user_id", "").strip()
    ip.write_text(
        f"sync_info = delete\nuser_id = {eff_uid}\nsetting_id = {sid}\nbase_id = {bid}\nupdated_time = {ts}\n",
        encoding="utf-8",
    )
    return True


def delete_user_bambu_profile(json_path: str) -> str:
    """
    Deletes a user Bambu Studio profile safely across all user folders:
    - If Bambu Cloud Sync ('sync_user_preset') is ON and a folder copy has a cloud setting_id,
      marks sync_info = delete in .info (instead of unlinking, which causes Bambu Cloud to re-download it!).
    - Otherwise (local-only or Cloud Sync OFF), deletes .json and .info immediately from disk.
    Returns 'queued_cloud_delete' or 'deleted_local'.
    """
    import time as _t

    p = Path(json_path)
    kind = p.parent.name
    stem = p.stem
    profile_name = stem
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"].strip():
                profile_name = d["name"].strip()
        except Exception:
            pass

    cloud_on = get_bambu_cloud_sync_enabled() is True
    now = int(_t.time())
    any_cloud_queued = False
    handled_dirs: set[Path] = set()

    for udir, uid in _get_all_bambu_user_dirs():
        kdir = udir / kind
        try:
            handled_dirs.add(kdir.resolve())
        except OSError:
            pass
        jp = kdir / f"{stem}.json"
        ip = kdir / f"{stem}.info"
        if not jp.exists() and not ip.exists():
            continue
        if cloud_on and _write_cloud_delete_tombstone(ip, uid, now):
            any_cloud_queued = True
        else:
            jp.unlink(missing_ok=True)
            ip.unlink(missing_ok=True)

    # Also handle the explicitly passed path if it lived outside _get_all_bambu_user_dirs()
    try:
        src_dir_resolved = p.parent.resolve()
    except OSError:
        src_dir_resolved = p.parent
    if src_dir_resolved not in handled_dirs:
        ip = p.with_suffix(".info")
        if cloud_on and _write_cloud_delete_tombstone(ip, "", now):
            any_cloud_queued = True
        else:
            p.unlink(missing_ok=True)
            ip.unlink(missing_ok=True)

    if kind == "machine":
        still_exists = False
        for udir_chk, _ in _get_all_bambu_user_dirs():
            mdir_chk = udir_chk / "machine"
            if not mdir_chk.is_dir():
                continue
            for jf_chk in mdir_chk.glob("*.json"):
                if _is_cloud_delete_tombstone(jf_chk):
                    continue
                try:
                    d_chk = json.loads(jf_chk.read_text(encoding="utf-8", errors="ignore"))
                    if str(d_chk.get("name") or jf_chk.stem).strip() == profile_name:
                        still_exists = True
                        break
                except Exception:
                    continue
            if still_exists:
                break
        if not still_exists:
            remove_bambu_profile_bed_type(profile_name)
            if profile_name != stem:
                remove_bambu_profile_bed_type(stem)

    return "queued_cloud_delete" if any_cloud_queued else "deleted_local"


def _is_cloud_delete_tombstone(json_path: Path) -> bool:
    """Return True if a Bambu Studio profile .json has a sidecar .info marked sync_info = delete."""
    try:
        info_path = json_path.with_suffix(".info")
        if not info_path.is_file():
            return False
        raw = info_path.read_text(encoding="utf-8", errors="ignore")
        return bool(re.search(r"^\s*sync_info\s*=\s*delete\s*$", raw, flags=re.IGNORECASE | re.MULTILINE))
    except OSError:
        return False


_WIN_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _sanitize_profile_filename(name: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f]+", "", str(name or ""))
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", cleaned).strip(" .")
    if not cleaned or cleaned in (".", ".."):
        raise ValueError("Nazwa profilu nie może być pusta.")
    if cleaned.upper() in _WIN_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned[:120].rstrip(" .")


def rename_user_bambu_profile(json_path: str, new_name: str) -> str:
    """Renames a Bambu Studio user profile (.json + .info) safely with collision checks and Cloud Sync tombstone support."""
    import time

    new_name = _sanitize_profile_filename(new_name)
    src = Path(json_path)
    if not src.exists():
        raise FileNotFoundError(f"Nie znaleziono pliku profilu: {json_path}")

    kind = src.parent.name
    old_stem = src.stem
    data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    if not isinstance(data, dict):
        raise ValueError("Plik profilu ma nieprawidłową strukturę JSON.")
    old_profile_name = str(data.get("name") or old_stem)
    info = _parse_info_file(src.with_suffix(".info"))
    base_id = info.get("base_id", "")

    same_file = (new_name.lower() == old_stem.lower()) if os.name == "nt" else (new_name == old_stem)
    target_primary = src.parent / f"{new_name}.json"
    if not same_file and target_primary.exists():
        raise ValueError(f"Profil o nazwie '{new_name}' już istnieje.")

    data["name"] = new_name
    if kind == "filament":
        data["filament_settings_id"] = [new_name]
    elif kind == "machine":
        data["printer_settings_id"] = new_name
    elif kind == "process":
        data["print_settings_id"] = new_name

    now = int(time.time())
    cloud_on = get_bambu_cloud_sync_enabled() is True
    old_bed_type = get_bambu_profile_bed_type(old_profile_name) if kind == "machine" else None

    target_dirs: List[Tuple[Path, str]] = []
    seen_dirs: set[Path] = set()
    for udir, uid in _get_all_bambu_user_dirs():
        kdir = udir / kind
        if (kdir / f"{old_stem}.json").exists() or kdir.resolve() == src.parent.resolve():
            target_dirs.append((kdir, uid))
            seen_dirs.add(kdir.resolve())
    if src.parent.resolve() not in seen_dirs:
        target_dirs.append((src.parent, info.get("user_id", "")))

    for kdir, uid in target_dirs:
        kdir.mkdir(parents=True, exist_ok=True)
        old_j = kdir / f"{old_stem}.json"
        old_i = kdir / f"{old_stem}.info"
        new_j = kdir / f"{new_name}.json"
        new_i = kdir / f"{new_name}.info"
        if same_file:
            if old_j.exists() and old_j.name != new_j.name:
                old_j.rename(new_j)
            if old_i.exists() and old_i.name != new_i.name:
                old_i.rename(new_i)
            new_j.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
            _write_updated_info_preserve_cloud(new_i, uid, base_id, now)
        else:
            if cloud_on and _write_cloud_delete_tombstone(old_i, uid, now):
                # Keep old .json+.info tombstone so Bambu Cloud deletes the old profile instead of resurrecting it
                pass
            else:
                old_j.unlink(missing_ok=True)
                old_i.unlink(missing_ok=True)
            new_j.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
            new_i.write_text(
                f"sync_info = create\nuser_id = {uid}\nsetting_id = \nbase_id = {base_id}\nupdated_time = {now}\n",
                encoding="utf-8",
            )

    if kind == "machine" and old_profile_name != new_name:
        if old_bed_type:
            set_bambu_profile_bed_type(new_name, old_bed_type, also_set_global_if_active=False)
        remove_bambu_profile_bed_type(old_profile_name)

    return str(target_primary)


def duplicate_user_bambu_profile(json_path: str, new_name: str) -> str:
    """Clones an existing Bambu Studio user profile under a new name with collision check & sync_info=create."""
    import time

    new_name = _sanitize_profile_filename(new_name)
    src = Path(json_path)
    if not src.exists():
        raise FileNotFoundError(f"Nie znaleziono pliku profilu: {json_path}")

    target_primary = src.parent / f"{new_name}.json"
    if target_primary.exists():
        raise ValueError(f"Profil o nazwie '{new_name}' już istnieje.")

    kind = src.parent.name
    old_stem = src.stem
    data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    if not isinstance(data, dict):
        raise ValueError("Plik profilu ma nieprawidłową strukturę JSON.")
    old_profile_name = str(data.get("name") or old_stem)
    info = _parse_info_file(src.with_suffix(".info"))
    base_id = info.get("base_id", "")

    data["name"] = new_name
    if kind == "filament":
        data["filament_settings_id"] = [new_name]
    elif kind == "machine":
        data["printer_settings_id"] = new_name
    elif kind == "process":
        data["print_settings_id"] = new_name

    now = int(time.time())
    target_dirs: List[Tuple[Path, str]] = []
    seen_dirs: set[Path] = set()
    for udir, uid in _get_all_bambu_user_dirs():
        kdir = udir / kind
        if (kdir / f"{old_stem}.json").exists() or kdir.resolve() == src.parent.resolve():
            target_dirs.append((kdir, uid))
            seen_dirs.add(kdir.resolve())
    if src.parent.resolve() not in seen_dirs:
        target_dirs.append((src.parent, info.get("user_id", "")))

    for kdir, uid in target_dirs:
        kdir.mkdir(parents=True, exist_ok=True)
        (kdir / f"{new_name}.json").write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        (kdir / f"{new_name}.info").write_text(
            f"sync_info = create\nuser_id = {uid}\nsetting_id = \nbase_id = {base_id}\nupdated_time = {now}\n",
            encoding="utf-8",
        )

    if kind == "machine":
        old_bed_type = get_bambu_profile_bed_type(old_profile_name)
        if old_bed_type:
            set_bambu_profile_bed_type(new_name, old_bed_type, also_set_global_if_active=False)

    return str(target_primary)


def _write_updated_info_preserve_cloud(info_p: Path, uid: str, fallback_base_id: str, now: int) -> None:
    """Update a user profile's .info in-place without wiping an existing Bambu Cloud setting_id (and always reviving from delete)."""
    cur_info = _parse_info_file(info_p)
    existing_sid = (cur_info.get("setting_id") or "").strip()
    base_id = (cur_info.get("base_id") or fallback_base_id or "").strip()
    try:
        prev_time = int(cur_info.get("updated_time", "0") or "0")
    except ValueError:
        prev_time = 0
    ts = max(now, prev_time + 5)
    if existing_sid:
        sync_state = "update"
        sid = existing_sid
    else:
        sync_state = "create"
        sid = ""
    info_p.write_text(
        f"sync_info = {sync_state}\nuser_id = {uid}\nsetting_id = {sid}\nbase_id = {base_id}\nupdated_time = {ts}\n",
        encoding="utf-8",
    )


_PROTECTED_PARAM_KEYS = {
    "name", "from", "type", "inherits", "version", "instantiation", "is_custom_defined",
    "compatible_printers", "filament_settings_id", "printer_settings_id", "print_settings_id",
}


def update_filament_profile_params(json_path: str, updates: Dict[str, str]) -> Dict[str, Any]:
    """Quick-edits numeric parameters on a user filament .json profile in-place without cloning into other user dirs."""
    import time

    src = Path(json_path)
    if not src.exists():
        raise FileNotFoundError(f"Nie znaleziono profilu: {json_path}")

    data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    if not isinstance(data, dict):
        raise ValueError("Plik profilu ma nieprawidłową strukturę JSON.")
    info = _parse_info_file(src.with_suffix(".info"))
    for key, val in updates.items():
        if key in _PROTECTED_PARAM_KEYS:
            continue
        v = str(val).strip()
        if not v:
            continue
        data[key] = [v]

    now = int(time.time())
    stem = src.stem
    kind = src.parent.name
    base_id = info.get("base_id", "")
    written_primary = False
    src_resolved = src.resolve()
    for udir, uid in _get_all_bambu_user_dirs():
        out_j = udir / kind / f"{stem}.json"
        if not out_j.exists() and out_j.resolve() != src_resolved:
            continue
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(out_j.with_suffix(".info"), uid, base_id, now)
        if out_j.resolve() == src_resolved:
            written_primary = True
    if not written_primary:
        src.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(src.with_suffix(".info"), info.get("user_id", ""), base_id, now)
    return data


def update_raw_user_profile_json(json_path: str, raw_data: Dict[str, Any]) -> Dict[str, Any]:
    """Updates any user Bambu Studio profile (.json) in-place with validated JSON dict without cloning into other user dirs."""
    import time

    src = Path(json_path)
    if not src.exists():
        raise FileNotFoundError(f"Nie znaleziono profilu: {json_path}")
    if not isinstance(raw_data, dict):
        raise ValueError("Profil JSON musi być obiektem JSON.")

    old_data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    if not isinstance(old_data, dict):
        old_data = {}
    merged = dict(raw_data)
    # Keep profile identity aligned with the existing file so we edit in-place without creating an orphan.
    for id_key in ("name", "from", "filament_settings_id", "printer_settings_id", "print_settings_id"):
        if old_data.get(id_key) is not None:
            merged[id_key] = old_data[id_key]
    if old_data.get("type") and not merged.get("type"):
        merged["type"] = old_data["type"]

    info = _parse_info_file(src.with_suffix(".info"))
    now = int(time.time())
    stem = src.stem
    kind = src.parent.name
    base_id = info.get("base_id", "")
    written_primary = False
    src_resolved = src.resolve()
    for udir, uid in _get_all_bambu_user_dirs():
        out_j = udir / kind / f"{stem}.json"
        if not out_j.exists() and out_j.resolve() != src_resolved:
            continue
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(merged, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(out_j.with_suffix(".info"), uid, base_id, now)
        if out_j.resolve() == src_resolved:
            written_primary = True
    if not written_primary:
        src.write_text(json.dumps(merged, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(src.with_suffix(".info"), info.get("user_id", ""), base_id, now)
    return merged


def export_user_profiles_zip(json_paths: List[str], zip_path: str) -> int:
    """Exports selected user Bambu Studio profiles (.json + .info) into a backup .zip."""
    count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for jp in json_paths:
            p = Path(jp)
            if not p.exists():
                continue
            kind = p.parent.name
            zout.write(p, f"{kind}/{p.name}")
            ip = p.with_suffix(".info")
            if ip.exists():
                zout.write(ip, f"{kind}/{ip.name}")
            count += 1
    return count


def import_user_profiles_zip(zip_path: str) -> List[str]:
    """Imports Bambu Studio user profiles from a backup .zip with Zip-Slip/bomb guards and cloud-safe .info writes."""
    import time

    now = int(time.time())
    imported: List[str] = []
    targets = _get_all_bambu_user_dirs()
    if not targets:
        raise FileNotFoundError("Nie znaleziono katalogu użytkownika Bambu Studio.")

    with zipfile.ZipFile(zip_path, "r") as zin:
        info_by_norm: Dict[str, zipfile.ZipInfo] = {}
        for zinfo in zin.infolist():
            norm = zinfo.filename.replace("\\", "/").lstrip("/")
            info_by_norm[norm] = zinfo

        for norm, zinfo in info_by_norm.items():
            if zinfo.is_dir() or not norm.endswith(".json"):
                continue
            if zinfo.file_size > 5_000_000:
                continue
            parts = norm.split("/")
            if len(parts) != 2 or parts[0] not in ("machine", "filament", "process"):
                continue
            if ".." in parts or parts[1].startswith("."):
                continue
            kind, fname = parts[0], parts[1]
            try:
                safe_stem = _sanitize_profile_filename(Path(fname).stem)
            except ValueError:
                continue

            try:
                raw_json = _read_zip_member_capped(zin, zinfo, _MAX_ZIP_META_BYTES).decode("utf-8-sig", errors="ignore")
                data = json.loads(raw_json)
            except Exception:
                continue
            if not isinstance(data, dict):
                continue

            info_norm = f"{kind}/{Path(fname).stem}.info"
            base_id = ""
            if info_norm in info_by_norm and info_by_norm[info_norm].file_size <= 64_000:
                for line in _read_zip_member_capped(zin, info_by_norm[info_norm], 64_000).decode("utf-8", errors="ignore").splitlines():
                    if line.strip().startswith("base_id") and "=" in line:
                        base_id = line.split("=", 1)[1].strip()

            for udir, uid in targets:
                kdir = udir / kind
                kdir.mkdir(parents=True, exist_ok=True)
                out_j = (kdir / f"{safe_stem}.json").resolve()
                if out_j.parent != kdir.resolve():
                    continue
                out_j.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
                _write_bambu_info_file(out_j.with_suffix(".info"), uid, base_id, now)
            imported.append(str(data.get("name") or safe_stem))
    return imported


_WEIGHT_SUFFIX_SPOOL_RE = re.compile(r"^(?:BambuSpool|SpoolPilot) #(\d+)\b.*?(?:\[\d+g\]|\(\d+g\))\.json$", re.I)
_CANONICAL_SPOOL_RE = re.compile(r"^(?:BambuSpool|SpoolPilot) #(\d+)\b.*\.json$", re.I)


def find_duplicate_bambuspools() -> Tuple[List[Path], List[Path]]:
    """
    Scans Bambu Studio user filament directories for legacy weight-suffixed ('[XXXg]' / '(XXXg)')
    and duplicate BambuSpool/SpoolPilot preset files. Returns (keep_files, old_duplicates).
    """
    keep: List[Path] = []
    old: List[Path] = []
    seen_dirs: set[Path] = set()

    for udir, _ in _get_all_bambu_user_dirs():
        fdir = udir / "filament"
        if not fdir.exists():
            continue
        try:
            rdir = fdir.resolve()
        except OSError:
            rdir = fdir
        if rdir in seen_dirs:
            continue
        seen_dirs.add(rdir)

        groups: Dict[str, List[Path]] = {}
        for pattern in ("BambuSpool #*.json", "SpoolPilot #*.json"):
            for p in fdir.glob(pattern):
                if _is_cloud_delete_tombstone(p):
                    continue
                m = _CANONICAL_SPOOL_RE.match(p.name)
                if m:
                    groups.setdefault(m.group(1), []).append(p)

        for spool_id, files in groups.items():
            canonical = [f for f in files if not _WEIGHT_SUFFIX_SPOOL_RE.match(f.name)]
            legacy = [f for f in files if _WEIGHT_SUFFIX_SPOOL_RE.match(f.name)]
            if canonical:
                canonical.sort(key=lambda x: (x.name.startswith("BambuSpool #"), x.stat().st_mtime), reverse=True)
                keep.append(canonical[0])
                old.extend(canonical[1:])
                old.extend(legacy)
            elif len(legacy) > 1:
                legacy.sort(key=lambda x: x.stat().st_mtime, reverse=True)
                keep.append(legacy[0])
                old.extend(legacy[1:])
    return keep, old


def cleanup_duplicate_bambuspools() -> Tuple[int, str]:
    """Backs up old BambuSpool/SpoolPilot duplicates and safely tombstones cloud-synced copies."""
    import time as _t
    _, old = find_duplicate_bambuspools()
    if not old:
        return 0, ""
    udir = _get_active_bambu_user_dir()
    if udir is None:
        return 0, ""
    backup_dir = udir / "_backup_old_spools"
    backup_dir.mkdir(parents=True, exist_ok=True)
    cloud_on = get_bambu_cloud_sync_enabled() is True
    now = int(_t.time())
    moved = 0
    for p in old:
        info = p.with_suffix(".info")
        ci = _parse_info_file(info) if info.exists() else {}
        has_sid = bool(ci.get("setting_id", "").strip())
        if cloud_on and has_sid:
            shutil.copy2(str(p), str(backup_dir / p.name))
            shutil.copy2(str(info), str(backup_dir / info.name))
            _write_cloud_delete_tombstone(info, ci.get("user_id", ""), now)
        else:
            shutil.move(str(p), str(backup_dir / p.name))
            if info.exists():
                shutil.move(str(info), str(backup_dir / info.name))
        moved += 1
    return moved, str(backup_dir)


_TRAILING_MVS_RE = re.compile(r"^(.*)\s*\((\d+(?:\.\d+)?)\)\s*$")
_LEGACY_UNNUMBERED_TUNED_RE = re.compile(r"^(Bambu\s+.+?@BBL\s+A1M?)\s*-\s*Tuned\s*$", re.IGNORECASE)
_LEGACY_PROC_UNDERSCORE_RE = re.compile(r"^\d+\.\d+mm\s+\[\d+_[345]\]\s+.*@BBL\s+A1M?\b", re.IGNORECASE)
_LEGACY_PROC_NUMBERED_RE = re.compile(r"^[1-4]\.\s+\d+\.\d+mm\s+.*@BBL\s+A1M?\b", re.IGNORECASE)


def find_all_duplicate_profiles() -> Dict[str, Any]:
    """
    Detects all duplicate & superseded user profiles in Bambu Studio across machine/filament/process:
      1. `exact_name` — multiple .json files in the same folder declaring the exact same profile name
      2. `legacy_bambuspool` — old weight-suffixed BambuSpool/SpoolPilot filament duplicates
      3. `superseded_filament` — older Tuned filament versions (e.g. old MVS `(24)` when `(26)` is installed,
         or un-numbered `... - Tuned` when the numbered `1..4` suite for that material is installed)
      4. `superseded_process` — pre-v8.3.55 `[1_3]`/`[1_4]`/`[1_5]` and `1. 0.20mm ...` profiles when the
         current 6-tier `[1/6]..[6/6]` 0.4 mm process suite is already installed.
    Never flags unrelated custom user profiles.
    """
    profs = list_user_bambu_profiles()
    items: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    def _add(path_str: str, kind: str, name: str, cat: str, reason_pl: str, reason_en: str, kept: str = "") -> None:
        key = str(Path(path_str).resolve()).lower() if path_str else ""
        if not key or key in seen_paths:
            return
        seen_paths.add(key)
        items.append(
            {
                "path": path_str,
                "kind": kind,
                "name": name,
                "category": cat,
                "reason_pl": reason_pl,
                "reason_en": reason_en,
                "superseded_by": kept,
            }
        )

    # 1. Legacy weight-suffixed BambuSpool/SpoolPilot duplicates
    _, rm_bs = find_duplicate_bambuspools()
    for p in rm_bs:
        _add(
            str(p),
            "filament",
            p.stem,
            "legacy_bambuspool",
            "Stary duplikat szpuli BambuSpool z wagą w nazwie",
            "Legacy weight-suffixed BambuSpool duplicate",
            "SpoolPilot / BambuSpool canonical",
        )

    # 2. Exact duplicate names inside each user folder (scan raw disk so hidden collisions are caught)
    for udir, _ in _get_all_bambu_user_dirs():
        for kind in ("machine", "filament", "process"):
            kdir = udir / kind
            if not kdir.is_dir():
                continue
            by_name: Dict[str, List[Tuple[str, Path]]] = {}
            for jf in sorted(kdir.glob("*.json")):
                if _is_cloud_delete_tombstone(jf):
                    continue
                try:
                    d = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
                    nm = str(d.get("name") or jf.stem).strip()
                except Exception:
                    nm = jf.stem
                by_name.setdefault(nm.lower(), []).append((nm, jf))
            for _, group in by_name.items():
                if len(group) <= 1:
                    continue
                # Keep newest mtime (or exact filename match)
                group.sort(key=lambda x: (x[1].stem.lower() == x[0].lower(), x[1].stat().st_mtime), reverse=True)
                keeper_name = group[0][0]
                for dup_name, dup_path in group[1:]:
                    _add(
                        str(dup_path),
                        kind,
                        dup_name,
                        "exact_name",
                        f"Identyczna nazwa profilu (zachowano: {group[0][1].name})",
                        f"Exact duplicate profile name (keeping: {group[0][1].name})",
                        keeper_name,
                    )

    # 3. Superseded Tuned Filament profiles (old MVS number or old un-numbered "- Tuned")
    # Exclude Bambu Cloud delete tombstones (sync_info = delete) so already-deleted profiles aren't re-flagged forever!
    fil_list = [
        f for f in profs.get("filament", [])
        if str((f.get("info") or {}).get("sync_info") or "").strip().lower() != "delete"
    ]
    installed_fil_names = {str(f.get("name", "")).strip() for f in fil_list}
    catalog_fil_names = {str(sp.get("bambu_name", "")).strip() for sp in FILAMENT_PRESET_SPECS.values()}

    # Map base name (without trailing "(MVS)") -> currently installed catalog name
    catalog_base_to_current: Dict[str, str] = {}
    catalog_prefix_has_numbered: Dict[str, str] = {}
    for cname in catalog_fil_names:
        if cname not in installed_fil_names:
            continue
        m_mvs = _TRAILING_MVS_RE.match(cname)
        if m_mvs:
            catalog_base_to_current[m_mvs.group(1).strip().lower()] = cname
        m_num = re.match(r"^(Bambu\s+.+?@BBL\s+A1M?)\s*-\s*[1-9]\s+", cname, re.IGNORECASE)
        if m_num:
            catalog_prefix_has_numbered.setdefault(m_num.group(1).strip().lower(), cname)

    for f in fil_list:
        fname = str(f.get("name", "")).strip()
        fpath = str(f.get("path", ""))
        if fname in catalog_fil_names:
            continue
        # 3a) Older MVS variant, e.g. "... - 3 Szybki Mniej Bezp (24)" when "(26)" is installed
        m_mvs = _TRAILING_MVS_RE.match(fname)
        if m_mvs:
            base_low = m_mvs.group(1).strip().lower()
            cur_name = catalog_base_to_current.get(base_low)
            if cur_name and cur_name != fname:
                _add(
                    fpath,
                    "filament",
                    fname,
                    "superseded_filament",
                    f"Starsza kalibracja MVS — zastąpiona przez: {cur_name}",
                    f"Older MVS calibration — superseded by: {cur_name}",
                    cur_name,
                )
                continue
        # 3b) Legacy un-numbered "... @BBL A1M - Tuned" when numbered 1..4 suite is installed
        m_leg = _LEGACY_UNNUMBERED_TUNED_RE.match(fname)
        if m_leg:
            pref_low = m_leg.group(1).strip().lower()
            cur_suite = catalog_prefix_has_numbered.get(pref_low)
            if cur_suite:
                _add(
                    fpath,
                    "filament",
                    fname,
                    "superseded_filament",
                    f"Starszy pojedynczy profil Tuned — zastąpiony pakietem poziomów (m.in. {cur_suite})",
                    f"Legacy single Tuned profile — superseded by tiered suite (e.g. {cur_suite})",
                    cur_suite,
                )

    # 4. Superseded pre-v8.3.55 Process profiles ([1_3], [1_4], [1_5], "1. 0.20mm ...")
    proc_list = [
        p for p in profs.get("process", [])
        if str((p.get("info") or {}).get("sync_info") or "").strip().lower() != "delete"
    ]
    installed_proc_names = {str(p.get("name", "")).strip() for p in proc_list}
    catalog_proc_names = {str(sp.get("bambu_name", "")).strip() for sp in PROCESS_PRESET_SPECS.values()}
    has_current_04_suite = sum(
        1 for sp in PROCESS_PRESET_SPECS.values()
        if str(sp.get("nozzle", "0.4")) == "0.4" and str(sp.get("bambu_name", "")).strip() in installed_proc_names
    ) >= 15

    if has_current_04_suite:
        for p in proc_list:
            pname = str(p.get("name", "")).strip()
            ppath = str(p.get("path", ""))
            if pname in catalog_proc_names:
                continue
            if _LEGACY_PROC_UNDERSCORE_RE.match(pname) or _LEGACY_PROC_NUMBERED_RE.match(pname):
                _add(
                    ppath,
                    "process",
                    pname,
                    "superseded_process",
                    "Starszy profil procesu (sprzed pakietu 6 poziomów [1/6]–[6/6])",
                    "Legacy process profile (superseded by 6-tier [1/6]–[6/6] suite)",
                    "0.4 mm [1/6]–[6/6] suite",
                )

    by_cat: Dict[str, int] = {
        "exact_name": 0,
        "legacy_bambuspool": 0,
        "superseded_filament": 0,
        "superseded_process": 0,
    }
    for it in items:
        c = it["category"]
        by_cat[c] = by_cat.get(c, 0) + 1

    return {
        "total_duplicates": len(items),
        "by_category": by_cat,
        "items": items,
    }


def cleanup_all_duplicate_profiles(paths: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Backs up and safely removes duplicate / superseded Bambu Studio profiles.
    Uses Bambu Cloud Sync tombstones when Cloud Sync is enabled so deleted copies never resurrect.
    """
    import time as _t

    scan = find_all_duplicate_profiles()
    candidates = scan["items"]
    if paths is not None:
        wanted = {str(Path(p).resolve()).lower() for p in paths if str(p).strip()}
        targets = [it for it in candidates if str(Path(it["path"]).resolve()).lower() in wanted]
    else:
        targets = candidates

    if not targets:
        return {
            "removed_count": 0,
            "deleted_local": 0,
            "queued_cloud_delete": 0,
            "backup_dir": "",
            "errors": [],
        }

    udir = _get_active_bambu_user_dir()
    backup_dir: Optional[Path] = None
    if udir is not None:
        backup_dir = udir / f"_backup_duplicates_{int(_t.time())}"
        backup_dir.mkdir(parents=True, exist_ok=True)

    deleted_local = 0
    queued_cloud = 0
    errors: List[str] = []

    for it in targets:
        p = Path(it["path"])
        try:
            if backup_dir is not None and p.is_file():
                sub_bkp = backup_dir / it["kind"]
                sub_bkp.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(sub_bkp / p.name))
                info = p.with_suffix(".info")
                if info.is_file():
                    shutil.copy2(str(info), str(sub_bkp / info.name))
            status = delete_user_bambu_profile(str(p))
            if status == "queued_cloud_delete":
                queued_cloud += 1
            else:
                deleted_local += 1
        except Exception as exc:
            errors.append(f"{it['name']}: {exc}")

    return {
        "removed_count": deleted_local + queued_cloud,
        "deleted_local": deleted_local,
        "queued_cloud_delete": queued_cloud,
        "backup_dir": str(backup_dir) if backup_dir else "",
        "errors": errors,
    }


_ALL_BAMBU_COMPAT_BASES = [
    "Bambu Lab A1 mini",
    "Bambu Lab A1",
    "Bambu Lab P1P",
    "Bambu Lab P1S",
    "Bambu Lab X1",
    "Bambu Lab X1 Carbon",
    "Bambu Lab X1E",
    "Bambu Lab H2D",
    "Bambu Lab H2D Laser",
]


def _get_orca_slicer_root() -> Optional[Path]:
    """Resolve OrcaSlicer config root ONLY when explicitly configured or sibling to active slicer root."""
    override = (os.environ.get("ORCASLICER_APPDATA_DIR") or "").strip()
    if override:
        p = Path(override)
        return p if p.exists() else None
    bs_root = _get_bambu_studio_root()
    if bs_root is not None:
        sib = bs_root.parent / "OrcaSlicer"
        if sib.exists():
            return sib
    return None


def _get_all_slicer_user_dirs() -> List[Tuple[Path, str, str]]:
    """Collect (user_dir, user_id, slicer_kind) targets for both Bambu Studio and OrcaSlicer."""
    out: List[Tuple[Path, str, str]] = [(udir, uid, "bambu") for udir, uid in _get_all_bambu_user_dirs()]
    orca_root = _get_orca_slicer_root()
    if orca_root is not None:
        uroot = orca_root / "user"
        numeric: List[Tuple[Path, str, str]] = []
        default_entry: List[Tuple[Path, str, str]] = []
        if uroot.exists():
            for d in uroot.iterdir():
                if not d.is_dir():
                    continue
                if d.name.isdigit():
                    numeric.append((d, d.name, "orca"))
                elif d.name == "default":
                    default_entry.append((d, "", "orca"))
            numeric.sort(key=lambda pair: pair[0].stat().st_mtime, reverse=True)
        out.extend(numeric + default_entry or [(uroot / "default", "", "orca")])
    return out


def _write_filament_profiles_to_bambu(preset_ids: List[str]) -> List[str]:
    """Writes selected FILAMENT_PRESET_SPECS into Bambu Studio & OrcaSlicer user filament directories without duplicates."""
    import time

    compat_all_no02 = [
        f"{m} {nz} nozzle"
        for m in _ALL_BAMBU_COMPAT_BASES
        for nz in ("0.4", "0.6", "0.8")
    ]
    compat_all_models = [
        f"{m} {nz} nozzle"
        for m in _ALL_BAMBU_COMPAT_BASES
        for nz in ("0.2", "0.4", "0.6", "0.8")
    ]

    all_slicer_dirs = _get_all_slicer_user_dirs()
    targets = [(udir / "filament", uid, skind) for udir, uid, skind in all_slicer_dirs]
    if not targets:
        raise FileNotFoundError("Nie znaleziono katalogu użytkownika Bambu Studio / OrcaSlicer.")

    bs_root = _get_bambu_studio_root()
    orca_root = _get_orca_slicer_root()
    sys_fdirs: List[Path] = []
    if bs_root is not None:
        sys_fdirs.append(bs_root / "system" / "BBL" / "filament")
    if orca_root is not None:
        sys_fdirs.append(orca_root / "system" / "BBL" / "filament")
    exe = _get_bambu_exe()
    if exe is not None:
        sys_fdirs.append(exe.parent / "resources" / "profiles" / "BBL" / "filament")

    preset_ver = _detect_bambu_preset_version()
    now = int(time.time())
    installed: List[str] = []

    for fdir, uid, skind in targets:
        fdir.mkdir(parents=True, exist_ok=True)
        # Ensure disable_ams_unload_end runs BEFORE anti_ooze_clean_tip regardless of caller ordering
        # so Anti-Ooze runs its safe no-AMS pressure-relief pull + chute wipe + M104 S0 cleanly.
        ordered_preset_ids = list(preset_ids)
        if "disable_ams_unload_end" in ordered_preset_ids and "anti_ooze_clean_tip" in ordered_preset_ids:
            idx_dis = ordered_preset_ids.index("disable_ams_unload_end")
            idx_ao = ordered_preset_ids.index("anti_ooze_clean_tip")
            if idx_dis > idx_ao:
                ordered_preset_ids.pop(idx_dis)
                ordered_preset_ids.insert(idx_ao, "disable_ams_unload_end")
        for pid in ordered_preset_ids:
            spec = FILAMENT_PRESET_SPECS.get(pid)
            if not spec:
                continue
            name = spec["bambu_name"]
            parent_name = spec["parent_name"]
            fallback_parent = spec.get("fallback_parent_name", "")
            fallback_bid = spec["fallback_bid"]
            ov = spec["filament_ov"]
            bid = fallback_bid
            found_primary = False
            existing_sys_dirs = [sfdir for sfdir in sys_fdirs if sfdir.exists()]
            for sfdir in existing_sys_dirs:
                pfile = sfdir / f"{parent_name}.json"
                if pfile.exists():
                    found_primary = True
                    try:
                        bid = json.loads(pfile.read_text(encoding="utf-8")).get("setting_id", fallback_bid)
                        break
                    except Exception:
                        pass
            if not found_primary and existing_sys_dirs and fallback_parent:
                for sfdir in existing_sys_dirs:
                    fb_file = sfdir / f"{fallback_parent}.json"
                    if fb_file.exists():
                        parent_name = fallback_parent
                        try:
                            bid = json.loads(fb_file.read_text(encoding="utf-8")).get("setting_id", fallback_bid)
                        except Exception:
                            pass
                        break
            compat_printers = compat_all_no02 if pid in _NO_02_NOZZLE_FILAMENTS else compat_all_models
            data: Dict[str, Any] = {
                "compatible_printers": list(compat_printers),
                "filament_settings_id": [name],
                "from": "User",
                "inherits": parent_name,
                "name": name,
                "version": preset_ver,
            }
            data.update(ov)
            safe_fname = _sanitize_profile_filename(name)
            if skind == "orca":
                out_fname = safe_fname if safe_fname.startswith(("SpoolPilot", "BambuSpool")) else f"SpoolPilot - {safe_fname}"
                alt_fname = safe_fname
            else:
                out_fname = safe_fname
                alt_fname = f"SpoolPilot - {safe_fname}"
            if alt_fname != out_fname:
                (fdir / f"{alt_fname}.json").unlink(missing_ok=True)
                (fdir / f"{alt_fname}.info").unlink(missing_ok=True)
            jpath = fdir / f"{out_fname}.json"
            ipath = fdir / f"{out_fname}.info"
            jpath.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
            _write_bambu_info_file(ipath, uid, bid, now)
            if name not in installed:
                installed.append(name)

    if not installed:
        installed = [FILAMENT_PRESET_SPECS[pid]["bambu_name"] for pid in preset_ids if pid in FILAMENT_PRESET_SPECS]
    return installed


def install_single_filament_to_bambu(preset_id: str) -> str:
    """Installs a single filament preset directly into Bambu Studio and returns its profile name."""
    if preset_id not in FILAMENT_PRESET_SPECS:
        raise ValueError(f"Nieznany preset filamentu: {preset_id}")
    names = _write_filament_profiles_to_bambu([preset_id])
    return names[0]


def install_all_tuned_filaments_to_bambu(only_safe: bool = False, only_core: bool = False) -> List[str]:
    """Installs tuned filament profiles into Bambu Studio (all 24, only safe, or core PLA Basic/Matte/PETG)."""
    ids = list(FILAMENT_PRESET_SPECS.keys())
    if only_core:
        ids = [pid for pid in ids if PRESET_BY_ID[pid].sub_group in ("PLA Basic", "PLA Matte", "PETG Basic", "PETG HF")]
    if only_safe:
        ids = [pid for pid in ids if FILAMENT_PRESET_SPECS[pid].get("risk") == "safe"]
    return _write_filament_profiles_to_bambu(ids)


def _is_safe_process_preset(pid: str, spec: Dict[str, Any]) -> bool:
    """Return True for conservative/balanced process presets (excluding aggressive draft/turbo/fast-express tiers)."""
    low = pid.lower()
    if any(tok in low for tok in ("turbo", "draft", "fast_express", "lightning")):
        return False
    ov = spec.get("process_ov") or {}
    def _num(val: Any) -> float:
        if isinstance(val, list) and val:
            val = val[0]
        try:
            return float(val)
        except (TypeError, ValueError):
            return 0.0
    if _num(ov.get("outer_wall_speed")) >= 180.0 or _num(ov.get("default_acceleration")) >= 7000.0:
        return False
    return True


def install_custom_process_profiles_to_bambu(
    preset_ids: Optional[List[str]] = None,
    nozzle: Optional[str] = None,
    only_safe: bool = False,
) -> List[str]:
    """Installs verified custom Bambu Lab / OrcaSlicer process profiles (all models, 0.2/0.4/0.6/0.8 mm nozzles) without duplicates."""
    import time

    if preset_ids is not None:
        ids = list(preset_ids)
    elif nozzle:
        ids = [pid for pid, sp in PROCESS_PRESET_SPECS.items() if sp.get("nozzle", "0.4") == nozzle]
    else:
        ids = list(PROCESS_PRESET_SPECS.keys())
    if only_safe:
        ids = [pid for pid in ids if pid in PROCESS_PRESET_SPECS and _is_safe_process_preset(pid, PROCESS_PRESET_SPECS[pid])]

    bs_root = _get_bambu_studio_root()
    orca_root = _get_orca_slicer_root()
    sys_pdirs: List[Path] = []
    if bs_root is not None:
        sys_pdirs.append(bs_root / "system" / "BBL" / "process")
    if orca_root is not None:
        sys_pdirs.append(orca_root / "system" / "BBL" / "process")
    exe = _get_bambu_exe()
    if exe is not None:
        sys_pdirs.append(exe.parent / "resources" / "profiles" / "BBL" / "process")

    targets = _get_all_slicer_user_dirs()
    if not targets:
        raise FileNotFoundError("Nie znaleziono katalogu użytkownika Bambu Studio / OrcaSlicer.")

    preset_ver = _detect_bambu_preset_version()
    now = int(time.time())
    installed: List[str] = []

    for udir, uid, _skind in targets:
        pdir = udir / "process"
        pdir.mkdir(parents=True, exist_ok=True)
        for pid in ids:
            spec = PROCESS_PRESET_SPECS.get(pid)
            if not spec:
                continue
            nz = spec.get("nozzle", "0.4")
            compat_printers = [f"{m} {nz} nozzle" for m in _ALL_BAMBU_COMPAT_BASES]
            name = spec["bambu_name"]
            parent_name = spec["parent_name"]
            bid = spec["fallback_bid"]
            for spdir in sys_pdirs:
                pfile = spdir / f"{parent_name}.json"
                if pfile.exists():
                    try:
                        bid = json.loads(pfile.read_text(encoding="utf-8")).get("setting_id", bid)
                        break
                    except Exception:
                        pass
            data: Dict[str, Any] = {
                "compatible_printers": compat_printers,
                "from": "User",
                "inherits": parent_name,
                "is_custom_defined": "0",
                "name": name,
                "print_settings_id": name,
                "version": preset_ver,
            }
            data.update(spec["process_ov"])
            safe_fname = _sanitize_profile_filename(name)
            pref_fname = safe_fname if safe_fname.startswith(("SpoolPilot", "BambuSpool")) else f"SpoolPilot - {safe_fname}"
            if pref_fname != safe_fname:
                (pdir / f"{safe_fname}.json").unlink(missing_ok=True)
                (pdir / f"{safe_fname}.info").unlink(missing_ok=True)
            (pdir / f"{pref_fname}.json").write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
            _write_bambu_info_file(pdir / f"{pref_fname}.info", uid, bid, now)
            if name not in installed:
                installed.append(name)

    if not installed:
        installed = [PROCESS_PRESET_SPECS[pid]["bambu_name"] for pid in ids if pid in PROCESS_PRESET_SPECS]
    return installed


def update_process_profile_params(json_path: str, updates: Dict[str, str]) -> Dict[str, Any]:
    """Quick-edits key parameters on a user process .json profile without cloning into other user dirs."""
    import time

    list_keys = {
        "outer_wall_speed", "inner_wall_speed", "sparse_infill_speed", "internal_solid_infill_speed",
        "top_surface_speed", "bridge_speed", "initial_layer_speed", "default_acceleration",
        "outer_wall_acceleration", "travel_short_distance_acceleration",
        "enable_overhang_speed", "overhang_2_4_speed", "overhang_3_4_speed", "overhang_4_4_speed",
    }
    src = Path(json_path)
    if not src.exists():
        raise FileNotFoundError(f"Nie znaleziono profilu procesu: {json_path}")

    data = json.loads(src.read_text(encoding="utf-8", errors="ignore"))
    if not isinstance(data, dict):
        raise ValueError("Plik profilu procesu ma nieprawidłową strukturę JSON.")
    info = _parse_info_file(src.with_suffix(".info"))
    for key, val in updates.items():
        if key in _PROTECTED_PARAM_KEYS:
            continue
        v = str(val).strip()
        if not v:
            continue
        if key == "sparse_infill_density" and not v.endswith("%"):
            v += "%"
        is_list_field = key in list_keys or isinstance(data.get(key), list)
        data[key] = [v] if is_list_field else v

    now = int(time.time())
    stem = src.stem
    kind = src.parent.name
    base_id = info.get("base_id", "")
    written_primary = False
    src_resolved = src.resolve()
    for udir, uid in _get_all_bambu_user_dirs():
        out_j = udir / kind / f"{stem}.json"
        if not out_j.exists() and out_j.resolve() != src_resolved:
            continue
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(out_j.with_suffix(".info"), uid, base_id, now)
        if out_j.resolve() == src_resolved:
            written_primary = True
    if not written_primary:
        src.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
        _write_updated_info_preserve_cloud(src.with_suffix(".info"), info.get("user_id", ""), base_id, now)
    return data
