"""
Detailed structured Polish descriptions (CO ROBI / NA CO UWAŻAĆ / G-CODE) and concise
card watch_out notes for every G-code preset in engine.PRESETS, ensuring 100% of presets
have thorough documentation.
"""
from __future__ import annotations

from typing import Dict, Tuple

# preset_id -> (rich_details, concise_watch_out)
PRESET_RICH_DOCS: Dict[str, Tuple[str, str]] = {
    "daily_driver_start": (
        "CO ROBI:\n"
        "• Najlepszy codzienny przyspieszacz startu dla A1 mini + AMS Lite — oszczędza ok. 2.5 minuty na KAŻDYM wydruku!\n"
        "• Zachowuje pełne ładowanie AMS (M620/M621), pewne bazowanie Z (G28 T145), wczytanie zapisanej siatki stołu (G29.2 S1) oraz korektę Textured PEI (-0.02 mm).\n"
        "• Pomija zbędne codzienne testy wibracji (M970/M974), długie szorowanie dyszy, kalibrację przepływu (M983), skraca linię rozruchową do 35 mm i ogranicza odpad startowy (Poop) o ~70%.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Przy zmianie ciemnego koloru (np. czarny → biały) może zostać minimalny ślad starego koloru na linii prime — wtedy użyj fabrycznego flushu lub dodaj skirt.\n"
        "• Po zdjęciu i ponownym założeniu płyty zrób raz pełne poziomowanie (checkbox Bed Leveling w Bambu Studio nadal działa!).",
        "100% AMS Safe; przy przejściu z czarnego na biały może wymagać krótkiego skirtu z powodu mniejszego flushu.",
    ),
    "turbo_start_ams": (
        "CO ROBI:\n"
        "• Maksymalnie odchudzony start z zachowanym ładowaniem AMS Lite (M620/M621) — skraca przygotowanie o ~3 minuty.\n"
        "• Wyłącza test wibracji, długie szorowanie dyszy, dynamiczną kalibrację przepływu (M983) i skraca przepłukiwanie dyszy do minimum.\n"
        "• Pozostawia włączoną zapisaną siatkę stołu (G29.2 S1) i grzanie równoległe dyszy (140°C podczas nagrzewania stołu).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Stosuj przy powtarzalnych wydrukach z tej samej szpuli i płyty — przed pierwszą serią dnia upewnij się, że końcówka dyszy jest czysta.",
        "Najszybszy start z AMS; przed serią upewnij się, że końcówka dyszy jest czysta (pomija długie szorowanie).",
    ),
    "parallel_preheat": (
        "CO ROBI:\n"
        "• Wprowadza równoległe podgrzewanie dyszy (M104 S140) w tym samym momencie, gdy stół dopiero się nagrzewa (M190).\n"
        "• Dzięki temu po osiągnięciu docelowej temperatury stołu dysza startuje już ze 140°C zamiast z zimnego pokoju (oszczędza 30–50 s i nie kapie plastikiem!).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• 140°C jest poniżej punktu topnienia PLA i PETG, więc dysza NIE kapie podczas bazowania Z i poziomowania stołu.",
        "100% bezpieczne (140°C nie topi PLA/PETG) — czysta oszczędność 30–50 s na każdym starcie.",
    ),
    "force_full_calibration": (
        "CO ROBI:\n"
        "• Odkomentowuje flagi M1002 (g29_before_print_flag=1 oraz extrude_cali_flag=1), wymuszając PEŁNE poziomowanie stołu (G29) i kalibrację przepływu (M983) przed wydrukiem.\n"
        "• Zapisuje nową siatkę stołu w pamięci drukarki (M500).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Wydłuża start o ok. 3–4 minuty — używaj po zmianie dyszy, założeniu nowej płyty roboczej albo nowej marki filamentu.",
        "Wydłuża start o ~3–4 min — idealne raz na nową płytę, dyszę lub nieznaną szpulę filamentu.",
    ),
    "short_prime_line": (
        "CO ROBI:\n"
        "• Podmienia fabryczną długą linię rozruchową (Prime Line na całą przednią krawędź stołu) na zgrabną, krótką linię 35 mm (X68 → X103).\n"
        "• Oszczędza ~8 s, mniej plastiku i zwalnia całą przednią krawędź stołu dla większych modeli.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• W 100% wystarczająca do nabicia ciśnienia w dyszy 0.4 mm (przy dyszy 0.8 mm może czasem wymagać 1 pętli skirtu).",
        "Oszczędza miejsce z przodu płyty i ~8 s; przy dużej dyszy 0.8 mm warto zostawić 1 pętlę skirtu.",
    ),
    "z_offset_plus_002": (
        "CO ROBI:\n"
        "• Podnosi dyszę na 1. warstwie o +0.02 mm (np. na Textured PEI zmienia G29.1 Z-0.02 na 0.00 mm).\n"
        "• Eliminuje przeprasowaną, szorstką, pofalowaną 1. warstwę i zmniejsza 'stopę słonia' (szczególnie przy PETG, który lubi mniej docisku!).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Jeśli na 1. warstwie zobaczysz prześwity między nitkami, nie używaj tego presetu — wybierz standard lub -0.02 mm.",
        "Świetny pod PETG i przy 'stopie słonia'; jeśli widać szczeliny między nitkami na 1. warstwie, wróć do 0.",
    ),
    "z_offset_minus_002": (
        "CO ROBI:\n"
        "• Dociska dyszę bliżej płyty o -0.02 mm (na Textured PEI zmienia G29.1 Z-0.02 na Z-0.04 mm).\n"
        "• Mocniej wprasowuje pierwszą warstwę w strukturę płyty — świetne na małe, łatwo odklejające się elementy z PLA.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• NIE używaj razem z PETG na gładkim PEI ani z SuperTack (model może przywrzeć zbyt mocno!).\n"
        "• Jeśli ekstruder klika na 1. warstwie, dysza jest za nisko — wyłącz ten preset.",
        "Mocniejszy docisk pod małe PLA; unikaj przy PETG na gładkiej płycie (ryzyko zbyt mocnego przywarcia).",
    ),
    "ultra_start_no_ams": (
        "CO ROBI:\n"
        "• Ekstremalnie szybki Start G-code (~40 sekund!) — całkowicie pomija sekwencję ładowania AMS (M620/M621), szorowanie, wibracje, ABL i przepłukiwanie.\n"
        "• Natychmiast grzeje stół i dyszę, robi szybki homing G28, wczytuje siatkę stołu (G29.2 S1) i rusza z drukiem!\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• UWAGA! Stosuj WYŁĄCZNIE gdy filament jest JUŻ załadowany w głowicy (np. z uchwytu zewnętrznego albo po wydruku z opcją 'Nie cofaj filamentu do AMS')!\n"
        "• Jeśli AMS cofnął filament po poprzednim wydruku, drukarka będzie drukować 'w powietrzu'!",
        "TYLKO gdy filament siedzi już w głowicy (bez ponownego ładowania AMS Lite — inaczej druk na pusto!).",
    ),
    "half_flush_poop": (
        "CO ROBI:\n"
        "• Zmniejsza ilość filamentu wypychanego przy starcie do rynienki (poop) ze standardowych ~100 mm do ok. 30 mm (-70% odpadu!).\n"
        "• Oszczędza ok. 20 sekund oraz kilka gramów filamentu przy każdym rozpoczęciu druku.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Idealny, gdy drukujesz kolejną rzecz tym samym lub podobnym kolorem; przy przejściu czarny → biały lepiej użyć pełnego flushu.",
        "Oszczędza -70% odpadu startowego; przy skoku czarny → biały może minimalnie zabarwić linię prime.",
    ),
    "plate_textured_pei": (
        "CO ROBI:\n"
        "• Przestawia projekt .3mf na 'Textured PEI Plate' (aktualizuje project_settings.config, plate_1.json oraz usuwa blokujące nadpisania płyty z MakerWorlda!).\n"
        "• Używa temperatur z pola textured_plate_temp oraz fabrycznego Z-offsetu -0.02 mm dopasowanego do chropowatej faktury PEI.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Upewnij się, że na drukarce rzeczywiście leży złota/czarna płyta teksturowana PEI, a nie gładka (na gładkiej -0.02 mm mocniej dociska).",
        "Czyści ukryte nadpisania płyt z MakerWorlda i włącza Textured PEI (Z-offset -0.02 mm).",
    ),
    "disable_vibration_sweep": (
        "CO ROBI:\n"
        "• Usuwa startowe brzęczenie silników i skan częstotliwości rezonansowych (komendy M970/M974) — oszczędza ok. 20 sekund i eliminuje hałas.\n"
        "• Drukarka nadal używa ostatnio zapisanej kompensacji drgań Input Shaper (M975 S1 zostaje aktywne!).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Po przestawieniu drukarki na inne biurko lub podłożeniu maty warto raz puścić pełną kalibrację wibracji z menu drukarki.",
        "Bezpieczne na co dzień (Input Shaper M975 S1 dalej działa!); powtórz kalibrację tylko po zmianie biurka.",
    ),
    "disable_flow_calibration": (
        "CO ROBI:\n"
        "• Usuwa dynamiczną kalibrację przepływu z początku wydruku (M983/M984) — oszczędza ok. 45 sekund i filament na paski testowe.\n"
        "• Drukarka korzysta z ostatniego zapisanego współczynnika K (Pressure Advance) dla danego filamentu.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Przy zmianie typu filamentu (np. z PLA na PETG albo TPU) warto jednorazowo włączyć Flow Dynamics Calibration.",
        "Oszczędza ~45 s; włącz jednorazowo przy zmianie materiału (np. PLA → PETG / TPU).",
    ),
    "disable_bed_leveling": (
        "CO ROBI:\n"
        "• Pomija pełne wielopunktowe sondowanie stołu (G29 A1), ale ZAWSZE zachowuje bezpieczne bazowanie Z (G28 T145) i wczytanie zapisanej siatki stołu (G29.2 S1)!\n"
        "• Oszczędza ok. 75–90 sekund przy każdym wydruku.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Po zmianie płyty roboczej (np. Textured PEI → Smooth PEI) lub wykrzywieniu stołu wykonaj raz pełne poziomowanie (ABL).",
        "Zachowuje zapisaną siatkę stołu (G29.2 S1)! Zrób pełny ABL raz po zmianie rodzaju płyty roboczej.",
    ),
    "skip_nozzle_wipe": (
        "CO ROBI:\n"
        "• Pomija długą procedurę wielokrotnego schładzania i szorowania dyszy na tylnej szczotce stołu — oszczędza ok. 60–75 sekund.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Sprawdź wzrokowo przed drukiem, czy na końcówce dyszy nie wisi twardy kawałek starego filamentu (mógłby zafałszować pomiar Z przy G28).\n"
        "• Świetnie łączy się z presetem 'Anty-nitka: czyszczenie końcówki dyszy po druku'!",
        "Oszczędza ~70 s; rzuć okiem czy dysza jest czysta przed startem (świetnie działa w parze z Anty-nitką!).",
    ),
    "no_prime_line": (
        "CO ROBI:\n"
        "• Całkowicie usuwa linię rozruchową (Prime Line) z przedniej krawędzi płyty — oszczędza ~12 s i pozwala wykorzystać 100% powierzchni stołu 180×180 mm.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Pierwsze 2–3 cm ściany modelu mogą mieć minimalnie słabsze ciśnienie w dyszy — przy modelach bez Brimu/Skirtu lepiej użyć 'Krótka linia 35 mm'.",
        "Używaj głównie gdy masz Brim/Skirt lub model zajmuje całą szerokość 180×180 mm.",
    ),
    "mute_sounds": (
        "CO ROBI:\n"
        "• Usuwa WSZYSTKIE komendy dźwiękowe głośniczka (M1006) zarówno ze Start G-code, jak i z End G-code.\n"
        "• Drukarka startuje i kończy wydruk w 100% bezgłośnie — idealne na noc!\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Połącz z '3× mrugnięcie LED (LAN MQTT + M960)', jeśli chcesz mieć ciche wizualne powiadomienie o zakończeniu.",
        "100% ciszy na starcie i końcu druku (usuwa M1006) — idealne do sypialni i na noc.",
    ),
    "mute_start_sound_only": (
        "CO ROBI:\n"
        "• Usuwa wyłącznie początkową melodię startową (M1006 w Start G-code), pozostawiając dźwięk zakończenia druku bez zmian.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Brak efektów ubocznych — idealne, gdy nie potrzebujesz fanfary przy każdym kliknięciu 'Print', ale chcesz usłyszeć koniec druku.",
        "Cisza na starcie, ale nadal usłyszysz melodię gdy wydruk się skończy.",
    ),
    "mute_end_sound_only": (
        "CO ROBI:\n"
        "• Usuwa wyłącznie końcową fanfarę po wydruku (M1006 w End G-code), zostawiając dźwięk startowy.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Świetne, gdy puszczasz druk wieczorem i wiesz, że skończy się późno w nocy.",
        "Brak fanfary po zakończeniu — idealne, gdy druk kończy się późno w nocy.",
    ),
    "disable_tangle_detect": (
        "CO ROBI:\n"
        "• Wyłącza czujnik splątania filamentu (M620.3 W1) na czas wydruku.\n"
        "• Przydatne, gdy szpula kartonowa albo ciężki zamiennik powoduje fałszywe pauzy 'Filament tangled'.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Przy faktycznie splątanej szpuli drukarka nie zapauzuje automatycznie — używaj tylko gdy masz problem z fałszywymi alarmami.",
        "Tylko gdy ciężka/kartonowa szpula wywołuje fałszywe pauzy splątania — wyłącza ochronę M620.3.",
    ),
    "disable_plate_detect": (
        "CO ROBI:\n"
        "• Usuwa krok sprawdzania kodu QR płyty roboczej (G39.4) ze Start G-code — oszczędza ~6 sekund i likwiduje błąd 'Build plate localization marker not detected'.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Obowiązkowe dla zamienników płyt (PEO/PEY/holo/karbon bez kodu QR) — pamiętaj tylko samemu sprawdzić, czy płyta leży na stole!",
        "Konieczne dla zamienników płyt bez kodu QR (G39.4 OFF); pilnuj ręcznie, żeby płyta była założona.",
    ),
    "disable_clump_detect": (
        "CO ROBI:\n"
        "• Usuwa procedurę 'Nozzle Clump Detection' (G39.3) z timelapse G-code — głowica przestaje co kilka warstw zjeżdżać na róg stołu sprawdzać, czy nie narósł glut na dyszy.\n"
        "• Eliminuje zgrubienia/nitki na szwie bocznym i skraca długie wydruki.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Na pierwszą warstwę zawsze rzuć okiem — przy poprawnym starcie ryzyko 'bloba' na dyszy jest minimalne.",
        "Usuwa irytujące zjazdy głowicy na bok (G39.3) i poprawia czystość szwu na ściankach.",
    ),
    "disable_spaghetti_detect": (
        "CO ROBI:\n"
        "• Wstrzykuje M981 S0 na 1. warstwie, wyłączając wykrywanie 'spaghetti' z kamery.\n"
        "• Pomaga przy bardzo nietypowych, ażurowych modelach (siatki, wazy, kratki), przy których kamera potrafi wywoływać fałszywe pauzy.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Wyłącza automatyczną pauzę przy odklejeniu modelu — na normalnych wydrukach bez nadzoru lepiej zostawić włączone.",
        "Używaj tylko na ażurowych/siatkowych modelach, które powodują fałszywe alarmy kamery.",
    ),
    "disable_logo_lamp": (
        "CO ROBI:\n"
        "• Wyłącza podświetlenie / lampkę głowicy (M960 S5 P0) na starcie wydruku — idealne do ciemnego trybu nocnego.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Podgląd z wbudowanej kamery Bambu Handy w ciemnym pokoju będzie całkowicie czarny bez tej lampki.",
        "Idealne na noc w ciemnym pokoju, ale kamera w Bambu Handy nie będzie oświetlać modelu.",
    ),
    "disable_pei_z_offset": (
        "CO ROBI:\n"
        "• Usuwa automatyczne obniżenie dyszy o -0.02 mm (G29.1 Z-0.02) dla płyty Textured PEI.\n"
        "• Przydatne, gdy masz gładką płytę zamienną lub gdy PETG za mocno wkleja się w teksturę.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Na oryginalnej chropowatej płycie Textured PEI może minimalnie osłabić przyczepność drobnych elementów z PLA.",
        "Używaj pod PETG lub gdy 1. warstwa jest przeprasowana; na małym PLA może lekko osłabić trzymanie.",
    ),
    "disable_motor_noise_cancel": (
        "CO ROBI:\n"
        "• Wyłącza aktywną redukcję hałasu silników (M982.2 S0) — wyłącznie do testów diagnostycznych lub porównawczych.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Drukarka będzie zauważalnie głośniejsza (wyraźne piszczenie silników krokowych) — na co dzień zalecane zostawić WŁĄCZONE!",
        "Drukarka będzie głośniejsza! Używaj wyłącznie do testów diagnostycznych.",
    ),
    "disable_ams_unload_end": (
        "CO ROBI:\n"
        "• Usuwa cięcie i cofanie filamentu do AMS Lite (M620 S255 / M621 S255) na końcu wydruku — filament zostaje w głowicy, oszczędzając ~25 s i kolejny 'poop' przy następnym druku tego samego koloru.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Świetne do serii identycznych wydruków z 1 koloru! Przed zmianą szpuli lub wielokolorowym drukiem kliknij 'Unload' na ekranie drukarki (albo użyj normalnego profilu z AMS).",
        "Filament zostaje w głowicy (oszczędza 25 s przy serii 1 koloru); przed zmianą koloru użyj Unload.",
    ),
    "speed_benchy_5min": (
        "CO ROBI:\n"
        "• Konfiguruje agresywny tryb SpeedBenchy na dyszę 0.4 mm: warstwa 0.30 mm, 1 szeroka ściana 0.50 mm, prędkości 400–500 mm/s, przyspieszenia 18 000 mm/s², bez timelapse, z zachowanym AMS Lite.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Używaj WYŁĄCZNIE z suchym Bambu PLA Basic (235–238°C) na czystej płycie Textured PEI (65°C)!\n"
        "• Na stromych nawisach lepiej sprawdzają się nasze pełne pliki Benchy z szeroką ścianą 0.66 mm (52% zakładki, zero dziur).",
        "Ekstremalny tryb testowy — wyłącznie suche Bambu PLA Basic i czysta płyta Textured PEI 65°C!",
    ),
    "sport_mode_124": (
        "CO ROBI:\n"
        "• Wstrzykuje M220 S124 (124% prędkości feedrate) dokładnie na początku 2. warstwy — dzięki temu 1. warstwa przykleja się bezpiecznie na 100%, a od 2. warstwy druk przyspiesza.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Na ekranie A1 mini nadal będzie wyświetlane '100% Standard' (LCD nie czyta M220 z G-code), a Bambu Studio nie przelicza czasu na podglądzie — ale fizycznie silniki przyspieszają!\n"
        "• Na małych modelach (jak Benchy) większy skok czasu daje wybór naszego szybkiego profilu Process (który podbija też przyspieszenia).",
        "Ekran LCD nadal pokaże 100% (normalne dla M220 w Bambu!); przy wysokim przepływie podbij dyszę o +5°C.",
    ),
    "ludicrous_166": (
        "CO ROBI:\n"
        "• Od 2. warstwy wstrzykuje M220 S166 (166% prędkości feedrate) oraz automatycznie podbija temperaturę dyszy o +10°C (do max 260°C), żeby hotend nadążył z topieniem.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Ekstremalna prędkość — wyłącznie pod proste bryły z PLA Basic/HS! Obserwuj druk: jeśli usłyszysz klikanie ekstrudera, natychmiast obniż prędkość na ekranie do 50% (Silent).\n"
        "• Ekran LCD nadal pokaże '100%' (nie aktualizuje ikonki od G-code M220).",
        "RYZYKO POŚLIZGU EKSTRUDERA na skomplikowanych modelach — tylko suche PLA Basic i obserwuj druk!",
    ),
    "disable_timelapse": (
        "CO ROBI:\n"
        "• Całkowicie czyści time_lapse_gcode — usuwa wszystkie komendy migawki kamery (M971) oraz zjazdy Clump Check (G39.3) wykonywane przy zmianach warstw.\n"
        "• Przyspiesza wielowarstwowe modele nawet o 10–15% i poprawia gładkość ścianek (brak mikro-pauz na szwie!).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Nie nagra się film poklatkowy (timelapse) na karcie SD (podgląd na żywo w Bambu Handy działa normalnie!).",
        "Brak filmu timelapse na karcie SD (podgląd kamery na żywo działa normalnie); czystsze ścianki i szybszy druk.",
    ),
    "strip_slow_modifiers": (
        "CO ROBI:\n"
        "• Usuwa ukryte bryły-modyfikatory (subtype='modifier_part') z pobranych plików .3mf (np. z MakerWorlda), które często sztucznie dławią prędkość lub gęstość w środku modelu.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• NIE stosuj, jeśli autor modelu celowo dodał modyfikator wzmacniający (np. 100% wypełnienia wokół otworu na śrubę) albo strefę bez podpór!",
        "Usuwa wszystkie ukryte bryły-modyfikatory z .3mf — sprawdź w podglądzie, czy nie były celowo wzmacniające.",
    ),
    "night_silent_mode": (
        "CO ROBI:\n"
        "• Wycisza wszystkie melodie M1006, od 2. warstwy włącza M220 S50 (50% prędkości), obniża przyspieszenia do miękkich 4000 mm/s² i ogranicza szum wentylatora do max 70%.\n"
        "• Drukarka staje się niemal bezgłośna — idealna na nocne wydruki w pokoju obok!\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Wydłuża czas druku ok. 1.7–2× oraz delikatnie zmniejsza nawiew (na bardzo stromych nawisach bez podpór pamiętaj o podporach).\n"
        "• Ekran LCD nadal pokaże '100%' mimo fizycznego zwolnienia o połowę (normalne dla M220).",
        "Wydłuża czas druku ~2×, ale obniża hałas do minimum; ekran LCD nadal pokazuje 100% mimo realnych 50%.",
    ),
    "silk_quality_walls": (
        "CO ROBI:\n"
        "• Ustawia wolną, stałą prędkość ścianki zewnętrznej (60 mm/s), miękkie przyspieszenie 3000 mm/s², niski jerk (6) i wyrównany szew (aligned).\n"
        "• Zapewnia jednolity, lustrzany połysk na całej wysokości modeli z PLA Silk i PLA Glossy — zero matowych pasów!\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Wydłuża wydruk o ok. 25–35%, ale różnica wizualna na PLA Silk jest spektakularna.",
        "Wydłuża druk o ~30%, ale daje perfekcyjny, równomierny lustrzany połysk na PLA Silk.",
    ),
    "bulletproof_first_layer": (
        "CO ROBI:\n"
        "• Zwalnia 1. warstwę do pewnego 35 mm/s (1200 mm/s², jerk 6), wyłącza wentylator na pierwszych 3 warstwach i podbija temperaturę stołu na 1. warstwie o +5°C (z bezpiecznym limitem ≤75°C dla A1 mini!).\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Ratuje trudne modele z małymi stykami i ostrymi rogami (bez konieczności dawania ogromnego Brimu).\n"
        "• Dodaje zaledwie ~30–60 s na początku druku.",
        "Dodaje tylko ~45 s na 1. warstwie, a drastycznie poprawia przyczepność małych części i ostrych rogów.",
    ),
    "temp_boost_10": (
        "CO ROBI:\n"
        "• Podbija temperaturę druku dyszy o +10°C (bezpiecznie ograniczone do max 260°C) zarówno w pliku .3mf, jak i w gotowym .gcode.\n"
        "• Poprawia spajanie warstw Z (większa wytrzymałość), połysk oraz przepływ przy szybszym druku.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Może delikatnie zwiększyć nitkowanie i pogorszyć najdrobniejsze strome nawisy — stosuj głównie przy szybkim druku lub dla mocniejszych części.",
        "Wzmacnia warstwy Z i przepływ, ale może lekko zwiększyć nitkowanie na drobnych detalach.",
    ),
    "keep_bed_warm": (
        "CO ROBI:\n"
        "• Zamiast wyłączać grzałkę stołu na końcu (M140 S0), utrzymuje stół ciepły na 55°C (M140 S55) po zakończeniu wydruku.\n"
        "• Oszczędza ~2 minuty grzania przy puszczaniu serii wydruków jeden po drugim.\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Pamiętaj wyłączyć stół na ekranie drukarki, jeśli nie puszczasz kolejnego wydruku — inaczej będzie grzał do automatycznego timeoutu drukarki!",
        "Pamiętaj wyłączyć stół po skończeniu serii wydruków (trzyma 55°C dla szybkiego kolejnego startu).",
    ),
    "present_print": (
        "CO ROBI:\n"
        "• Na sam koniec wydruku wysuwa stół maksymalnie do przodu (Y180) i parkuje głowicę czysto po lewej stronie (X-13), poza płytą roboczą.\n"
        "• Wygodnie zdejmujesz gotowy wydruk bez sięgania pod suwnicę!\n\n"
        "⚠️ NA CO UWAŻAĆ:\n"
        "• Upewnij się, że z przodu drukarki jest wolna przestrzeń na pełny wyjazd stołu (Y180).",
        "Upewnij się, że przed A1 mini nic nie stoi — stół wyjeżdża maksymalnie do przodu (Y180).",
    ),
}
