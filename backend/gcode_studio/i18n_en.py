"""Complete English (EN) catalog translations for SpoolPilot G-code & Profile Studio.

Covers 100% of:
- 12 M1006 Melodies
- 86 G-code / .3mf / Filament Presets (names, descriptions, warnings, details, badges)
- 120 Nozzle Process Profiles (0.2 / 0.4 / 0.6 / 0.8 mm)
- Profile Manager sync-status badges and human summaries
"""
from __future__ import annotations

from typing import Any, Dict

BADGE_EN: Dict[str, str] = {
    "AMS Safe": "AMS Safe",
    "G-code": "G-code",
    "Silent": "Silent",
    "Speed": "Speed",
    "Uwaga": "Caution",
    "Uwaga: Bez AMS": "Caution: No AMS",
    "🟢 Bezpieczny": "🟢 Safe",
    "🟡 Ostrożnie": "🟡 Caution",
    "🟠 Mniej bezpieczny": "🟠 Less Safe",
    "🔴 Ryzyko / Limit": "🔴 Risk / Limit",
}

MELODY_EN: Dict[str, Dict[str, str]] = {
    "short_beep": {
        "label": "Short 'Beep' (0.3s)",
        "desc": "Subtle single 0.3s beep replacing the long factory Bambu tune — great for office or late-evening prints.",
        "watch_out": "Short and gentle — unobtrusive at night or in an office.",
    },
    "triple_alert": {
        "label": "Triple 'Beep-Beep-Beep'",
        "desc": "Crisp, clear triple finish alert audible from another room without playing a full song.",
        "watch_out": "Clear and brief (~1s) — easy to hear from the next room.",
    },
    "zen_gong": {
        "label": "Quiet 'Zen Gong' (calm)",
        "desc": "Soft, low, relaxing dual-tone chord (55% volume) like a Tibetan gong — pleasant in the evening.",
        "watch_out": "Intentionally quiet (L55) — may be faint behind closed doors.",
    },
    "mario": {
        "label": "Super Mario Bros",
        "desc": "Iconic Super Mario Bros opening motif (E-E-E-C-E-G-G4) — a 3D printing classic!",
        "watch_out": "100% volume — for prints finishing at 3 AM, pick Silence or Zen Gong instead.",
    },
    "starwars": {
        "label": "Star Wars – Imperial March",
        "desc": "Darth Vader's Imperial March when your print finishes — awesome for black or mechanical parts!",
        "watch_out": "Plays ~3.5s at full A1 mini speaker volume.",
    },
    "tetris": {
        "label": "Tetris (Korobeiniki)",
        "desc": "Energetic, instantly recognizable classic Tetris theme!",
        "watch_out": "Upbeat daytime melody (~3.5s).",
    },
    "zelda": {
        "label": "Zelda – Secret Found",
        "desc": "Short, magical secret-discovery chime from The Legend of Zelda — ideal print-complete signal!",
        "watch_out": "Short (~1.5s) and pleasant — never gets annoying on back-to-back prints.",
    },
    "nokia": {
        "label": "Nokia Ringtone (Classic)",
        "desc": "The immortal Nokia ringtone (Gran Vals) — guaranteed to turn heads in the whole house!",
        "watch_out": "High-pitched, very loud notes (~2.5s) — audible even through closed doors.",
    },
    "mission_impossible": {
        "label": "Mission Impossible",
        "desc": "Spy theme from Mission Impossible — celebrate pulling off risky support-free prints!",
        "watch_out": "Rhythmic and distinct (~3s).",
    },
    "harry_potter": {
        "label": "Harry Potter (Hedwig's Theme)",
        "desc": "Magical Hedwig's Theme from Harry Potter — great vibe for miniatures and props!",
        "watch_out": "Calm, melodic sequence (~3.5s) at 90% volume.",
    },
    "pacman": {
        "label": "Pac-Man Start",
        "desc": "Classic arcade Pac-Man start jingle — quick and energetic!",
        "watch_out": "Short, lively retro arcade chime (~2.5s).",
    },
    "victory_fanfare": {
        "label": "Victory Fanfare (FF Victory)",
        "desc": "Iconic Final Fantasy victory fanfare (Ta-ta-ta-TAAA!) — the ultimate reward after a long print!",
        "watch_out": "Bold, triumphant fanfare (~2.5s).",
    },
}

PRESET_EN: Dict[str, Dict[str, str]] = {
    "daily_driver_start": {
        "name": "Daily Fast Start (AMS Safe)",
        "short_desc": "Everyday sweet spot: keeps AMS load + fast purge + short prime line (~2.5 min faster).",
        "watch_out": "100% AMS Safe; switching from black to white may benefit from a short skirt due to reduced start purge.",
    },
    "turbo_start_ams": {
        "name": "Turbo Start (AMS Safe)",
        "short_desc": "Saves ~2.5 min on startup while KEEPING full AMS filament loading!",
        "watch_out": "Fastest AMS start; verify nozzle tip is clean before batch runs (skips long nozzle scrub).",
    },
    "parallel_preheat": {
        "name": "Parallel Fast Preheat",
        "short_desc": "Removes unnecessary cooldown to 100°C and heats bed & nozzle together.",
        "watch_out": "100% safe (140°C does not ooze PLA/PETG) — pure 30–50s time savings every print.",
    },
    "force_full_calibration": {
        "name": "Force Full ABL + Flow Calibration",
        "short_desc": "Forces full bed mesh leveling (G29) and flow dynamics calibration (M983) at start.",
        "watch_out": "Adds ~3–4 min at start — ideal once after swapping a build plate, nozzle, or new filament brand.",
    },
    "short_prime_line": {
        "name": "Short Prime Line (35 mm)",
        "short_desc": "Shortens the front test prime line to a neat 35 mm strip.",
        "watch_out": "Saves front bed space and ~8s; with a large 0.8 mm nozzle keep 1 skirt loop.",
    },
    "z_offset_plus_002": {
        "name": "Z-Offset +0.02 mm (Less Squish)",
        "short_desc": "Raises nozzle +0.02 mm on layer 1 (reduces elephant foot / great for PETG).",
        "watch_out": "Great for PETG and elephant foot; if layer 1 shows gaps between lines, revert to 0.",
    },
    "z_offset_minus_002": {
        "name": "Z-Offset -0.02 mm (More Squish)",
        "short_desc": "Lowers nozzle -0.02 mm on layer 1 (stronger adhesion when lines have gaps).",
        "watch_out": "Extra grip for small PLA parts; avoid with PETG on Smooth PEI (may bond too tightly).",
    },
    "ultra_start_no_ams": {
        "name": "Ultra Start (No AMS Reload)",
        "short_desc": "Express ~15s start when filament is ALREADY loaded in the toolhead.",
        "watch_out": "ONLY use when filament is already in the toolhead (skips AMS Lite load — otherwise prints air!).",
    },
    "half_flush_poop": {
        "name": "Poop Saver (-70% Start Waste)",
        "short_desc": "Reduces initial startup filament purge from 100 mm down to 25 mm.",
        "watch_out": "Saves ~70% startup poop; dark-to-white swaps may slightly tint the prime line.",
    },
    "bed_heat_soak_2min": {
        "name": "Bed Heat Soak (2 min)",
        "short_desc": "Waits 2 minutes after bed reaches temperature before probing — stops corner warping!",
        "watch_out": "Adds 2 min to start, significantly improving corner adhesion on large parts and PETG.",
    },
    "plate_textured_pei": {
        "name": "Build Plate: Textured PEI Plate",
        "short_desc": "Switches .3mf project to the factory Textured PEI Plate.",
        "watch_out": "Clears hidden MakerWorld plate overrides and applies Textured PEI (-0.02 mm Z-offset).",
    },
    "plate_smooth_pei": {
        "name": "Build Plate: Smooth PEI / High Temp Plate",
        "short_desc": "Switches .3mf project to the Smooth PEI / High Temp Plate.",
        "watch_out": "Use glue stick as a release layer for PETG on Smooth PEI so it doesn't bond permanently!",
    },
    "plate_supertack": {
        "name": "Build Plate: Bambu Cool Plate SuperTack",
        "short_desc": "Switches .3mf project to SuperTack (low bed temp ~45°C PLA / ~70°C PETG).",
        "watch_out": "SuperTack grips very tightly — let parts cool slightly and flex gently to remove.",
    },
    "plate_3rdparty_peo": {
        "name": "Build Plate: 3rd-Party PEO / PEY / Holo (QR OFF)",
        "short_desc": "Sets Smooth/High Temp plate and automatically disables QR plate detection (G39.4)!",
        "watch_out": "Wash PEO/PEY pattern plates with warm dish soap (finger oils ruin adhesion).",
    },
    "plate_cool": {
        "name": "Build Plate: Bambu Cool Plate",
        "short_desc": "Sets Bambu Cool Plate in .3mf (35°C for PLA, 0.00 mm Z-offset).",
        "watch_out": "Always apply glue stick on Cool Plate as a release agent to protect the sticker.",
    },
    "disable_vibration_sweep": {
        "name": "Disable Vibration Sweep (M970/M974)",
        "short_desc": "Skips startup motor buzz and resonance sweep (~20s faster).",
        "watch_out": "Safe for daily use (Input Shaper M975 S1 stays active!); re-run only if you move the printer.",
    },
    "disable_flow_calibration": {
        "name": "Disable Flow Calibration (M983)",
        "short_desc": "Skips dynamic flow calibration at start (~45s faster + less waste).",
        "watch_out": "Saves ~45s; run once whenever switching material family (e.g., PLA → PETG / TPU).",
    },
    "disable_bed_leveling": {
        "name": "Disable Bed Leveling (ABL G29)",
        "short_desc": "Skips G29 bed mesh scan and reuses saved mesh (~60–90s faster).",
        "watch_out": "Keeps saved bed mesh (G29.2 S1)! Run full ABL once after changing build plate type.",
    },
    "skip_nozzle_wipe": {
        "name": "Skip Nozzle Wipe Scrub",
        "short_desc": "Skips the long startup nozzle-wipe routine (~70s faster, less wiper wear).",
        "watch_out": "Saves ~70s; glance at nozzle tip before starting (pairs great with Anti-Ooze Clean Tip!).",
    },
    "no_prime_line": {
        "name": "Disable Prime Line",
        "short_desc": "Removes the front-edge purge/prime strip.",
        "watch_out": "Best used when Brim/Skirt is enabled or the model spans the full 180×180 mm width.",
    },
    "mute_sounds": {
        "name": "Mute ALL Sounds (Silent)",
        "short_desc": "Silences both startup and finish melodies (strips M1006).",
        "watch_out": "100% silent start and finish — ideal for bedrooms and overnight printing.",
    },
    "mute_start_sound_only": {
        "name": "Mute Start Melody Only",
        "short_desc": "Silent print startup while keeping the finish notification chime.",
        "watch_out": "No beep on start, but you still hear the finish melody when the print completes.",
    },
    "mute_end_sound_only": {
        "name": "Mute Finish Melody Only",
        "short_desc": "Prevents waking you up at 3 AM when an overnight print finishes.",
        "watch_out": "No end fanfare — ideal for prints finishing late at night.",
    },
    "disable_tangle_detect": {
        "name": "Disable AMS Tangle Detection (M620.3)",
        "short_desc": "Disables filament tangle sensor (prevents false pauses on cardboard spools).",
        "watch_out": "Only use when heavy/cardboard spools trigger false tangle pauses — disables M620.3 guard.",
    },
    "disable_plate_detect": {
        "name": "Disable Build Plate QR Check (G39.4)",
        "short_desc": "Skips plate QR verification (ideal for 3rd-party plates without QR codes).",
        "watch_out": "Required for third-party plates without QR (G39.4 OFF); double-check a plate is installed.",
    },
    "disable_clump_detect": {
        "name": "Disable Nozzle Clump Check",
        "short_desc": "Removes periodic toolhead edge-travel blob checks (G39 / G39.3).",
        "watch_out": "Eliminates distracting side-travel moves (G39.3) and improves wall seam cleanliness.",
    },
    "disable_spaghetti_detect": {
        "name": "Disable Spaghetti Detection (M981)",
        "short_desc": "Disables M981 S1 — prevents false pauses on dark filament or lattice meshes.",
        "watch_out": "Only use on dark/mesh models that cause false camera alarms.",
    },
    "disable_logo_lamp": {
        "name": "Turn Off Toolhead Logo LED",
        "short_desc": "Turns off front logo light (M960 S5 P0) for dark-room / night printing.",
        "watch_out": "Great for dark bedrooms, though Bambu Handy live camera won't illuminate the print.",
    },
    "disable_pei_z_offset": {
        "name": "Disable Auto Textured PEI Z-Offset (-0.02)",
        "short_desc": "Removes automatic G29.1 Z-0.02 offset for Textured PEI plates.",
        "watch_out": "Useful for PETG or over-squished layer 1; may slightly reduce grip on tiny PLA parts.",
    },
    "disable_motor_noise_cancel": {
        "name": "Disable Motor Noise Cancellation (M982.2)",
        "short_desc": "Disables M982.2 S1 stepper cog noise reduction at startup.",
        "watch_out": "Printer will be noticeably louder! Use for diagnostics only.",
    },
    "disable_ams_unload_end": {
        "name": "Keep Filament Loaded at End (No AMS Unload)",
        "short_desc": "Leaves filament in the toolhead after print (zero purge waste for same-color batches!).",
        "watch_out": "Filament stays loaded (saves 25s on single-color runs); manually Unload before swapping colors.",
    },
    "speed_benchy_5min": {
        "name": "SpeedBenchy ~7 min (Flat Deck + Safe 26 mm³/s)",
        "short_desc": "Fast 100%-scale Benchy with clean deck and zero extruder skipping (AMS Safe).",
        "watch_out": "Extreme benchmark preset — use dry Bambu PLA Basic and clean 65°C Textured PEI only!",
    },
    "sport_mode_124": {
        "name": "Sport Mode 124% (from Layer 2)",
        "short_desc": "Layer 1 prints safely at 100%, then switches to M220 S124 from layer 2 onward.",
        "watch_out": "Printer LCD still displays 100% (normal for M220 on Bambu); bump nozzle +5°C if flow is high.",
    },
    "ludicrous_166": {
        "name": "Ludicrous Mode 166% (+10°C Nozzle)",
        "short_desc": "Engages M220 S166 from layer 2 and boosts nozzle temperature +10°C!",
        "watch_out": "EXTRUDER SKIP RISK on intricate geometry — dry PLA Basic only and monitor the print!",
    },
    "disable_timelapse": {
        "name": "Disable Timelapse / Clump Moves",
        "short_desc": "Removes per-layer timelapse camera parking moves and clump checks.",
        "watch_out": "No SD timelapse video recorded (live camera still works); cleaner walls and faster print.",
    },
    "strip_slow_modifiers": {
        "name": "Strip Hidden Slow Modifiers (.3mf)",
        "short_desc": "Removes hidden speed-limiting modifier meshes embedded in downloaded .3mf files.",
        "watch_out": "Removes all modifier meshes in the .3mf — check preview in case any were structural reinforcements.",
    },
    "night_silent_mode": {
        "name": "Night / Silent Mode (50% + Mute)",
        "short_desc": "Sets M220 S50 from layer 2, mutes chimes, and softens accelerations.",
        "watch_out": "Doubles print time (~2×) for whisper-quiet operation; LCD still reads 100% despite running at 50%.",
    },
    "silk_quality_walls": {
        "name": "Silk / Glossy Smooth Walls",
        "short_desc": "Caps outer walls at 60 mm/s and acceleration at 3000 mm/s² for even shine.",
        "watch_out": "Adds ~30% print time, delivering a uniform mirror-like sheen on PLA Silk.",
    },
    "bulletproof_first_layer": {
        "name": "Bulletproof 1st Layer (Adhesion+)",
        "short_desc": "Slows layer 1 to 35 mm/s, boosts bed +5°C, and keeps fan off for 3 layers.",
        "watch_out": "Adds only ~45s on layer 1 while dramatically boosting adhesion on small parts and sharp corners.",
    },
    "temp_boost_10": {
        "name": "Nozzle Temp Boost (+10°C)",
        "short_desc": "Raises nozzle temperature by +10°C for stronger layer bonding and higher flow.",
        "watch_out": "Boosts Z-strength and melt flow, though fine details may show slightly more stringing.",
    },
    "zhop_off": {
        "name": "Z-Hop OFF (0 mm — Flat PLA / Max Crispness)",
        "short_desc": "Disables Z-hop (z_hop=0) for faster travel and zero Z-pause stringing on simple flat PLA prints.",
        "watch_out": "Best for flat, stable PLA parts — avoid on tall thin towers, curled overhangs, or tree supports.",
    },
    "zhop_spiral_04": {
        "name": "Z-Hop Spiral 0.4 mm (Anti-String: PETG / PLA / Figurines)",
        "short_desc": "Spiral Lift 0.4 mm (above 0.2 mm) — twists and breaks ooze strings cleanly on PETG and multi-island prints.",
        "watch_out": "Best all-round anti-stringing Z-hop for PETG & PLA; skips layer 1 (above 0.2 mm) for a clean bottom.",
    },
    "zhop_slope_04": {
        "name": "Z-Hop Slope 0.4 mm (Fast & Smooth: PLA Silk / Aesthetics)",
        "short_desc": "Slope Lift 0.4 mm (above 0.2 mm) — smooth angled lift without seam blobs, ideal for PLA Silk and decorative shells.",
        "watch_out": "Fast sloped lift for clean outer seams on PLA Silk; use Normal 0.8 mm for tall thin towers.",
    },
    "zhop_overhang_06": {
        "name": "Z-Hop Overhangs & Infill 0.6 mm (Anti-Scrape)",
        "short_desc": "Spiral Lift 0.6 mm + avoid crossing walls — eliminates nozzle scraping over Grid infill and curled overhangs.",
        "watch_out": "Stops nozzle grinding on infill and curled edges (+ enables reduce_crossing_wall).",
    },
    "zhop_safe_08": {
        "name": "Z-Hop High 0.8 mm (Tall / Thin Parts & Tree Supports)",
        "short_desc": "Vertical Normal Lift 0.8 mm + avoid crossing walls — prevents the nozzle from knocking over tall parts or supports.",
        "watch_out": "Maximum collision clearance for tall narrow parts & tree supports; keep filament dry to avoid wisps.",
    },
    "tree_support_antiknock": {
        "name": "🌲 Tree Support Anti-Knock (Tree Strong + 2 Walls + Gyroid + Z-Hop)",
        "short_desc": "Stops tree support snapping/knock-over on A1 / A1 mini: Tree Strong, 2 branch wall loops, 8 mm tree brim, Gyroid infill, avoid crossing walls, 0.6 mm Spiral Lift & calm 80 mm/s support speed.",
        "details": (
            "WHAT IT DOES:\n"
            "• Switches supports to Tree Strong with 2 wall loops (tree_support_wall_count=2), 3 mm branch diameter, 6° flare angle, and a wide 8 mm tree brim welded to the build plate.\n"
            "• Replaces collision-prone crossing infill (Grid/Cubic) with non-crossing Gyroid, enables Avoid Crossing Walls (reduce_crossing_wall=1), and adds 0.6 mm Spiral Lift Z-Hop.\n"
            "• Calms support speed to 80 mm/s (interface 60 mm/s) and travel to 350 mm/s (4000 mm/s² accel) so tall branches never wobble or snap on bedslingers.\n\n"
            "WHEN TO USE:\n"
            "• Tall figurines, sculptures, deep overhangs, or slender tree branches that get knocked over mid-print.\n\n"
            "WATCH OUT:\n"
            "• Works on .3mf projects (re-slice in Bambu Studio). Wash your PEI plate with warm dish soap and orient tall narrow models along the Y-axis!"
        ),
        "watch_out": "Works on .3mf projects (re-slice in Bambu Studio); 2 wall loops + 8 mm brim use ~5–8% more support plastic for rock-solid reliability.",
    },
    "zhop_miniatures_02": {
        "name": "Z-Hop Miniatures / 0.2 mm Nozzle (0.2 mm Spiral)",
        "short_desc": "Delicate Spiral Lift 0.2 mm (above 0.16 mm) — precision clearance for 0.2 mm nozzles, RPG minis, and fine text.",
        "watch_out": "Tailored for 0.2 mm nozzles & fine ≤0.12 mm layers (use 0.4–0.6 mm for thicker ≥0.24 mm layers).",
    },
    "zhop_custom": {
        "name": "Z-Hop Custom Height (mm)",
        "short_desc": "Enter your exact custom Z-hop height (0.0 – 2.0 mm) in the parameter panel.",
        "watch_out": "Safe range 0.0–2.0 mm; enter the exact height in mm in the sidebar parameter box after selecting.",
    },
    "keep_bed_warm": {
        "name": "Keep Bed Warm After Print (55°C)",
        "short_desc": "Keeps bed at 55°C after finishing for instant back-to-back printing.",
        "watch_out": "Remember to turn off the bed heater once your print batch is complete.",
    },
    "present_print": {
        "name": "Present Print Forward (Bed to Front)",
        "short_desc": "Safely clears toolhead off-bed (X-13) and slides bed forward for easy removal.",
        "watch_out": "Ensure clear space in front of the printer — bed extends fully forward (Y180).",
    },
    "auto_eject_cool": {
        "name": "Auto-Eject (Soft-Torque M17 Y0.3 Push Off)",
        "short_desc": "Cools 7 min, drops Y-motor torque to 30% (M17 Y0.3 — stalls gently if stuck!), pushes off & re-homes Y.",
        "watch_out": "Soft M17 Y0.3 fuse + back-clearance guard + G28 Y — loose PLA on Textured PEI ONLY (never SuperTack / PETG!).",
    },
    "anti_ooze_clean_tip": {
        "name": "Anti-Ooze Clean Tip (End G-code)",
        "short_desc": "Safe -3 mm pre-cut retract (-4.8 mm total, clog-free), immediate heater off (M104 S0) + 6s fan freeze (M400 P6000), and 3× collision-guarded wiper snap.",
        "watch_out": "Stays safely inside the meltzone (no heatbreak clogs, no 60-100s M109 S140 fan roar over the purge wiper); eliminates hanging nozzle strings.",
    },
    "pause_at_layer": {
        "name": "Pause at Layer (Color Swap / Magnets)",
        "short_desc": "Inserts a native Bambu pause (M400 U1) at your chosen layer number.",
        "watch_out": "Check slicer preview to pick the exact layer right before enclosing magnets/nuts.",
    },
    "melody_short_beep": {
        "name": "End Melody: 🔉 Short 'Beep' (0.3s)",
        "short_desc": "Replaces the long finish song with a subtle single beep.",
        "watch_out": "Short and quiet — ideal for offices and evening prints.",
    },
    "melody_triple_alert": {
        "name": "End Melody: 🔔 Triple 'Beep-Beep-Beep'",
        "short_desc": "Crisp triple finish alert easily heard from another room!",
        "watch_out": "Clear and brief (~1s) — easy to hear across rooms.",
    },
    "melody_zen_gong": {
        "name": "End Melody: 🧘 Quiet 'Zen Gong' (calm)",
        "short_desc": "Soft, low relaxing gong chord (55% volume) — pleasant at night.",
        "watch_out": "Softened (L55) and gentle — great for evening prints.",
    },
    "melody_mario": {
        "name": "End Melody: 🍄 Super Mario Bros",
        "short_desc": "Printer plays the Super Mario Bros theme (M1006) when done!",
        "watch_out": "100% volume (~2.5s) — tap ▶ Play to preview first!",
    },
    "melody_starwars": {
        "name": "End Melody: ⚔️ Star Wars – Imperial March",
        "short_desc": "Printer plays the Imperial March from Star Wars at print completion!",
        "watch_out": "100% volume (~3.5s) — tap ▶ Play on the card to preview.",
    },
    "melody_tetris": {
        "name": "End Melody: 🧱 Tetris (Korobeiniki)",
        "short_desc": "Energetic classic Tetris melody (M1006) on print completion!",
        "watch_out": "Upbeat daytime tune (~3.5s) — preview with ▶ Play!",
    },
    "melody_zelda": {
        "name": "End Melody: 🗡️ Zelda – Secret Found",
        "short_desc": "Short magical secret-found jingle from Zelda (~1.5s)!",
        "watch_out": "Short (~1.5s) and very pleasant completion chime.",
    },
    "melody_nokia": {
        "name": "End Melody: 📱 Nokia Ringtone (Classic)",
        "short_desc": "The immortal Nokia ringtone (M1006) — everyone at home will hear it!",
        "watch_out": "Very loud, high-pitched (~2.5s) — impossible to miss.",
    },
    "melody_mission_impossible": {
        "name": "End Melody: 🕵️ Mission Impossible",
        "short_desc": "Spy theme from Mission Impossible (M1006) after a successful print!",
        "watch_out": "Rhythmic, bold theme (~3s) — preview with ▶ Play.",
    },
    "melody_harry_potter": {
        "name": "End Melody: ⚡ Harry Potter (Hedwig's Theme)",
        "short_desc": "Magical Harry Potter motif (M1006) when your print finishes!",
        "watch_out": "Gentler than Nokia/Mario (~3.5s) — preview right on the card.",
    },
    "melody_pacman": {
        "name": "End Melody: 🎮 Pac-Man Start",
        "short_desc": "Retro arcade Pac-Man jingle (M1006) on print finish!",
        "watch_out": "Lively retro arcade chime (~2.5s).",
    },
    "melody_victory_fanfare": {
        "name": "End Melody: 🏆 Victory Fanfare (FF Victory)",
        "short_desc": "Triumphant victory fanfare (Ta-ta-ta-TAAA!) for a grand finale!",
        "watch_out": "Bold, loud celebration fanfare (~2.5s).",
    },
    "wait_bed_cool_39": {
        "name": "Bed Cooldown to ~39°C (5 min, Safe — No M190 R!)",
        "short_desc": "Actively cools part & plate +10 mm above print for 5 min (300s, ~39°C) with 5-point sweep.",
        "watch_out": "100% collision-guarded on A1 & A1 mini (zero HMS errors!); adds 5 min (300s) strong +10 mm fan sweep.",
    },
    "post_print_fan_cool_90s": {
        "name": "Quick Part Cooldown (90s Fan 100%)",
        "short_desc": "Short 90s version of +10 mm overhead fan cooling — sets the part fast without waiting 5 min for bed.",
        "watch_out": "Short 90s variant (+10 mm strong airflow above model, full A1/A1 mini collision guard); no need to pair with 39°C cooldown.",
    },
    "slow_anneal_cooldown": {
        "name": "Slow Anti-Warp Cooldown (55°C → Cool)",
        "short_desc": "Steps bed down gently (2 min at 55°C, then 3 min cool) — prevents PETG warping.",
        "watch_out": "Reduces thermal stress on thick PETG parts (~5 min gentle cooldown, zero HMS errors).",
    },
    "cool_park_center_mqtt": {
        "name": "❄️💨 Live Sweep +10 mm Over Model to Target °C (LAN MQTT)",
        "short_desc": "Hovers +10 mm above the model with 100% fan and continuously sweeps over the part via LAN MQTT until bed cools to exact target °C, then parks & presents the plate!",
        "watch_out": "Guarded against 'by object' and max Z ceiling (max_z - 5 mm). Automatically parks toolhead aside, presents the bed, and disables steppers once cooled.",
    },
    "end_lamp_blink_signal": {
        "name": "Visual Alert: 3× LED Blink on Finish",
        "short_desc": "Flashes camera/chamber LED 3× via SpoolPilot LAN MQTT on A1/A1 mini/P1S (and M960 logo lamp on X1C)!",
        "watch_out": "On A1 / A1 mini / P1S Bambu firmware ignores M960 in G-code — SpoolPilot blinks the physical LED over LAN MQTT automatically.",
    },
    "end_showcase_pose": {
        "name": "Photo / Camera Showcase Pose (Y180 + Light)",
        "short_desc": "Slides bed forward (Y180), parks toolhead aside (X-13), and turns light on for photos.",
        "watch_out": "Make sure there is clear space in front of the printer for full Y180 bed extension.",
    },
    "pla_basic_ultra_safe": {
        "name": "PLA Basic [1/4]: Ultra Safe / Quality (18 mm³/s)",
        "short_desc": "215°C, 18 mm³/s, fan 60–100%, slow-down 6s / 30 mm/s — crisp walls and zero clogs.",
        "watch_out": "~15–25% slower on large models; add a Brim in cool rooms (<18°C).",
    },
    "tuned_pla_basic": {
        "name": "PLA Basic [2/4]: Daily Tuned (23 mm³/s)",
        "short_desc": "Everyday sweet spot: 225°C, 23 mm³/s, flow 0.98, fan 50–100%, bed 65→62°C.",
        "watch_out": "100% safe daily driver; for tiny spikes (<3s/layer) prefer Ultra Safe.",
    },
    "pla_basic_fast_sport": {
        "name": "PLA Basic [3/4]: Fast / Less Safe (24 mm³/s)",
        "short_desc": "232°C, boosted 24 mm³/s, fan 70–100%, slow-down 3s / 60 mm/s — noticeably faster.",
        "watch_out": "Near 0.4 mm nozzle limit! Dry Bambu PLA Basic/HS only — budget PLA may click.",
    },
    "pla_basic_turbo_limit": {
        "name": "PLA Basic [4/4]: Turbo Limit / Speed (25 mm³/s)",
        "short_desc": "238°C, calibrated 25 mm³/s ceiling, fan 80–100%, slow-down 2s / 80 mm/s (SpeedBenchy).",
        "watch_out": "HOTEND LIMIT! Watch the print on 0.4 mm (best on 0.6/0.8 mm). Dry PLA Basic only!",
    },
    "pla_matte_safe_matte": {
        "name": "PLA Matte [1/4]: Safe / Pure Matte (16 mm³/s)",
        "short_desc": "215°C, 16 mm³/s, flow 0.97, fan 55–100% — deepest uniform matte with zero gloss bands.",
        "watch_out": "Gorgeous deep matte, though lower Z-strength — best for decor & figurines, not load-bearing parts.",
    },
    "tuned_pla_matte": {
        "name": "PLA Matte [2/4]: Daily Tuned (22 mm³/s)",
        "short_desc": "Sweet spot: 225°C, flow 0.97, 22 mm³/s, fan 45–90% — stronger layers & clean matte look.",
        "watch_out": "Daily driver for Matte; tiny details may turn slightly satin instead of chalky matte.",
    },
    "pla_matte_strong_z": {
        "name": "PLA Matte [3/4]: Strong Z-Layers (Warm, 20 mm³/s)",
        "short_desc": "232°C, 20 mm³/s, flow 0.98, gentle fan 30–65% — maximum durability from PLA Matte.",
        "watch_out": "Finish turns slightly satin; steep unsupported overhangs soften slightly due to lower fan.",
    },
    "pla_matte_fast_risk": {
        "name": "PLA Matte [4/4]: Fast / Less Safe (23 mm³/s)",
        "short_desc": "235°C, boosted 23 mm³/s, fan 65–100%, slow-down 3s / 55 mm/s — fast Matte boxes.",
        "watch_out": "Matte fillers can lose sheen above 23 mm³/s on 0.4 mm! Simple shapes & dry spool only.",
    },
    "petg_basic_ultra_safe": {
        "name": "PETG Basic [1/4]: Ultra Safe / Zero Stringing (11 mm³/s)",
        "short_desc": "245→248°C, calm 11 mm³/s, fan 20–45%, retract 0.7 + Wipe 1.8 + Spiral Lift.",
        "watch_out": "Cleanest finish, slower speed. Always dry PETG first and let bed cool before removing!",
    },
    "tuned_petg_basic": {
        "name": "PETG Basic [2/4]: Daily Tuned (14 mm³/s)",
        "short_desc": "Renewed PETG Basic V3.0: 245→250°C, 14 mm³/s, slow-down 6s / 25 mm/s, overhangs 80%, Spiral Lift.",
        "watch_out": "Great daily profile (renewed PETG Basic V3.0); avoid fast bridges (>90 mm/s); add +0.02 Z-Offset if layer 1 drags.",
    },
    "petg_basic_strong": {
        "name": "PETG Basic [3/4]: Heavy-Duty Strong (12 mm³/s, 258°C)",
        "short_desc": "252→258°C, 12 mm³/s, flow 0.96, low fan 10–25% — maximum layer fusion strength.",
        "watch_out": "Strongest weld, but softer overhangs & more stringing. ALWAYS wait for plate cooldown!",
    },
    "petg_basic_fast_risk": {
        "name": "PETG Basic [4/4]: Fast / Less Safe (16.5 mm³/s)",
        "short_desc": "252→260°C, boosted 16.5 mm³/s, fan 35–65% (overhangs 90%), slow-down 4s / 35 mm/s.",
        "watch_out": "PETG Basic melt limit! Risk of dull weak layers, blobs & skipping — bone-dry spool only!",
    },
    "tuned_petg_hf": {
        "name": "PETG HF [1/2]: Daily Tuned (19.5 mm³/s)",
        "short_desc": "240→248°C, bed 72→70°C, safe 19.5 mm³/s, 3-layer fan off, Spiral Lift + 1.5 mm Wipe.",
        "watch_out": "PETG HF absorbs moisture very quickly — always dry the spool to avoid bubbles & rough walls.",
    },
    "petg_hf_fast_risk": {
        "name": "PETG HF [2/2]: Fast / Less Safe (21 mm³/s)",
        "short_desc": "245→258°C, calibrated 21 mm³/s, fan 35–65% (overhangs 95%), slow-down 4s / 40 mm/s.",
        "watch_out": "BONE-DRY PETG HF ONLY! Moist filament at 21 mm³/s & 258°C foams and leaves pinholes.",
    },
    "tuned_pla_silk": {
        "name": "PLA Silk / Silk+ (Mirror Gloss, 12 mm³/s)",
        "short_desc": "230°C, 12 mm³/s, outer walls 55 mm/s — uniform mirror sheen without matte bands.",
        "watch_out": "Do NOT enable Sport mode (124%) — speeding up ruins mirror gloss and creates dull bands.",
    },
    "tuned_generic_pla_hs": {
        "name": "Generic PLA HS (Sunlu / eSUN / Rosa3D, 18 mm³/s)",
        "short_desc": "220°C, safe 18 mm³/s (up from 12!), ~35% faster on third-party PLA spools.",
        "watch_out": "For budget PLA brands, watch for dull matte finishes at 18 mm³/s (add +5°C if needed).",
    },
    "tuned_pla_tough": {
        "name": "PLA Tough / PLA+ (High Z-Strength, 21 mm³/s)",
        "short_desc": "225°C, 21 mm³/s, gentler fan 40–80% — maximizes inter-layer bonding.",
        "watch_out": "Strong Z-layers, but still softens above ~55°C (choose PETG for car/sunlight parts).",
    },
    "tuned_pla_wood_marble": {
        "name": "PLA Wood / Marble (Anti-Clog, 14 mm³/s)",
        "short_desc": "220°C, safe 14 mm³/s, short 0.5 mm retraction — prevents fiber clogs (0.4 mm+ nozzle).",
        "watch_out": "Do NOT use on 0.2 mm nozzle! Don't leave nozzle idle while hot; flush with regular PLA afterward.",
    },
    "tuned_pla_cf": {
        "name": "PLA-CF Carbon Fiber (Smooth Matte, 15 mm³/s)",
        "short_desc": "230°C, 15 mm³/s, flow 0.97, fan 50–80% — REQUIRES hardened steel nozzle!",
        "watch_out": "ABRASIVE! Requires a Hardened Steel nozzle — quickly wears out standard stainless nozzles!",
    },
    "tuned_pla_glow": {
        "name": "PLA Glow-in-the-Dark (16 mm³/s)",
        "short_desc": "225°C, 16 mm³/s, fan 50–100% — REQUIRES hardened steel nozzle!",
        "watch_out": "EXTREMELY ABRASIVE! Wears standard nozzles and AMS feeders — use Hardened Steel!",
    },
    "tuned_petg_translucent": {
        "name": "PETG Translucent (Glass Effect, 6 mm³/s)",
        "short_desc": "255→250°C, ultra-slow 6 mm³/s, flow 1.01, fan 10–25% — maximum clarity.",
        "watch_out": "Very slow print (6 mm³/s); pair with 100% Aligned Rectilinear infill for true glass clarity.",
    },
    "tuned_generic_petg": {
        "name": "Generic PETG (Sunlu / eSUN / Spectrum, 12 mm³/s)",
        "short_desc": "248→252°C, 12 mm³/s (up from 8!), fan 25–50% (instead of 90%), Spiral Lift.",
        "watch_out": "Dry new PETG spools first; if stringing occurs, drop temp by 5°C or run a Temp Tower.",
    },
    "tuned_petg_cf": {
        "name": "PETG-CF Carbon Fiber (Rigid Parts, 10 mm³/s)",
        "short_desc": "255→258°C, 10 mm³/s, fan 15–35%, Spiral Lift — REQUIRES hardened steel nozzle!",
        "watch_out": "Needs Hardened Steel nozzle (0.6 mm recommended) and very dry spool — may clog 0.4 mm.",
    },
    "tuned_tpu_for_ams": {
        "name": "Bambu TPU for AMS (68D, AMS Safe, 12 mm³/s)",
        "short_desc": "230°C, 12 mm³/s, 68D Shore — the ONLY Bambu TPU engineered for AMS / AMS Lite! Zero stringing.",
        "watch_out": "Works in AMS / AMS Lite! Stiffer 68D Shore — dry 70°C/8h and apply light glue stick on PEI.",
    },
    "tuned_tpu_95a_hf": {
        "name": "Bambu TPU 95A HF (Fast Flexible, 9 mm³/s)",
        "short_desc": "230°C, fast steady 9 mm³/s (High-Flow), retract 0.4 mm / 25 mm/s — EXTERNAL spool holder ONLY!",
        "watch_out": "NO AMS Lite (external spool holder only)! Dry 70°C/8h — ~2.5× faster than standard 95A.",
    },
    "tuned_tpu_95a": {
        "name": "Bambu TPU 95A (Classic / Ultra Safe, 5 mm³/s)",
        "short_desc": "230°C, ultra-safe 5 mm³/s, retract 0.4 mm / 25 mm/s — EXTERNAL spool holder ONLY!",
        "watch_out": "DO NOT use in AMS Lite (external spool holder only)! Safest profile for any 95A TPU — use glue stick on PEI.",
    },
    "tuned_tpu_90a_soft": {
        "name": "Bambu TPU 90A / 85A (Ultra Soft, 2.2 mm³/s)",
        "short_desc": "225°C, ultra-slow 2.2 mm³/s, micro-retract 0.2 mm @ 15 mm/s — low-friction external spool ONLY!",
        "watch_out": "NO AMS Lite & DISABLE Flow Dynamics! 2.2 mm³/s cap; for 85A use 0.6/0.8 mm nozzle & low-friction spool.",
    },
}

PROCESS_EN: Dict[str, Dict[str, str]] = {
    # --- 0.4 mm (31) ---
    "proc_008_1_miniatures": {"desc": "Resin-like ultra detail on 0.4 mm nozzle: 0.08 mm, 3 walls, Gyroid 12%, 55 mm/s, back Scarf Joint, Tree Slim supports ready.", "watch_out": "Very long print time — best for small figurines, busts & miniatures (pair with PLA Matte [1/4] or PLA Basic [1/4])."},
    "proc_008_2_display": {"desc": "Smooth display models, jewelry & lithophanes: 3 walls, Gyroid 15%, Arachne, 90 mm/s, monotonic top.", "watch_out": "Noticeably faster than [1/3] while keeping nearly invisible layers on gentle curves."},
    "proc_008_3_fast": {"desc": "Fastest 0.08 mm: 2 walls, non-crossing Crosshatch 12%, 130 mm/s, 5000 mm/s² accel.", "watch_out": "Works best with dry PLA Basic / Matte; for PLA Silk choose [1/3] or 0.12mm [2/5]."},
    "proc_012_1_figurines": {"desc": "Miniatures & figurines: 0.12 mm, 3 walls, 6 top layers, slow 65 mm/s, back Scarf Joint, Tree Slim supports.", "watch_out": "Long print time, outstanding surface quality — pair with PLA Matte [1/4] or PLA Basic [1/4]."},
    "proc_012_2_silk_mirror": {"desc": "Mirror-like uniform gloss for PLA Silk / Silk+: constant 50 mm/s outer wall, 1800 accel, Scarf Joint, Gyroid 15%.", "watch_out": "Do not turn on Sport mode (124%) — steady low speed is the secret to mirror gloss!"},
    "proc_012_3_balanced": {"desc": "0.12 mm sweet spot: 3 walls, Gyroid 15%, Arachne, 110 mm/s — ~30% faster than Ultra Detail.", "watch_out": "Great for decor, small enclosures, keychains, and crisp fine text."},
    "proc_012_4_gears": {"desc": "Small gears, threads & tight tolerances: 4 walls, Gyroid 25%, +0.05 mm hole compensation, 95 mm/s.", "watch_out": "xy_hole_compensation = +0.05 mm ensures screws and bearings fit cleanly without drilling!"},
    "proc_012_5_fast": {"desc": "Fastest 0.12 mm: 2 walls, non-crossing Crosshatch 12%, 150 mm/s, 6000 mm/s² accel.", "watch_out": "For glossy PLA Silk pick [2/5] instead."},
    "proc_016_1_display": {"desc": "0.16 mm display & gift finish: 3 walls, Gyroid 15%, hidden Scarf Joint seam, calm 85 mm/s without ghosting.", "watch_out": "Very smooth finish & even sheen at ~35% longer time than 0.20 mm."},
    "proc_016_2_silk_matte": {"desc": "Steady calm 60 mm/s outer walls (zero gloss banding on PLA Matte & Silk!), 3 walls, Gyroid 15%.", "watch_out": "Eliminates horizontal sheen bands across geometry changes — great for vases and decor."},
    "proc_016_3_optimal": {"desc": "Favorite all-rounder between 0.12 & 0.20 mm: fine layers, 2 walls, Gyroid 15%, Arachne, 140 mm/s.", "watch_out": "Sweet spot when you want noticeably smoother surfaces than 0.20 mm without waiting forever."},
    "proc_016_4_strong": {"desc": "Threads, gears & precision mechanisms: 0.16 mm, 4 walls, Gyroid 25%, calm 110 mm/s.", "watch_out": "Excellent thread accuracy and strong inter-layer weld (PLA+ & PETG)."},
    "proc_016_5_fast": {"desc": "Fast 0.16 mm: 2 walls, Crosshatch 12%, 185 mm/s, 7500 mm/s² accel — smooth like 0.16, fast like 0.20!", "watch_out": "For tiny details or PETG prefer tier [3/5]."},
    "proc_020_1_ultra_quiet": {"desc": "Cleanest & quietest 0.20 mm: 3 walls, Gyroid 15%, Scarf Joint, 90 mm/s, 3500 accel — ideal overnight!", "watch_out": "Slower than Standard, with zero ghosting, uniform walls, and much quieter printer noise."},
    "proc_020_2_daily_gold": {"desc": "Best daily replacement for factory 0.20mm Standard: Gyroid 15% (no nozzle scraping!), Arachne, 0.1 mm elephant-foot comp, fast travels.", "watch_out": "100% safe go-to profile for 90% of daily PLA Basic, PLA Matte & PETG prints."},
    "proc_020_3_petg_clean": {"desc": "Tailored for PETG Basic: Gyroid 15% + avoid crossing walls, 3 walls, slow overhangs & 35 mm/s layer 1.", "watch_out": "Pair with dry PETG Basic [1/4] or [2/4] — eliminates cobwebs and nozzle blobs!"},
    "proc_020_4_ironed_top": {"desc": "Top-surface Ironing enabled (35 mm/s, 15% flow) — flat lids, plaques & enclosures feel injection-molded!", "watch_out": "Works best on PLA Basic & Matte; PETG may slightly string during ironing."},
    "proc_020_5_strong_tech": {"desc": "4 walls (1.7 mm!), 5 top/bottom layers, Gyroid 25%, calm 110 mm/s — high mechanical strength!", "watch_out": "Uses ~40% more plastic — ideal for brackets, gears, workshop & car parts."},
    "proc_020_6_extreme_tough": {"desc": "Maximum armor: 6 walls (~2.5 mm solid shell!), 6 top/bottom layers, Gyroid 40%, 100 mm/s!", "watch_out": "Heavy & slower — built for high-load mechanical parts (tools, hooks, bike/car mounts)."},
    "proc_020_7_fast_express": {"desc": "Fastest watertight 0.20 mm: Crosshatch 12%, 4 top layers (0.8 mm), 200 mm/s, 8000 accel — ~25% faster with no pinholes.", "watch_out": "For PLA Silk and display pieces choose [1/7] or 0.16mm [1/5]."},
    "proc_020_8_tpu_flex": {"desc": "Dedicated 0.4 mm TPU profile: steady 50–60 mm/s (no pressure surges!), 3 walls, Gyroid 15%, avoid crossing walls (zero stringing!).", "watch_out": "Pair with Bambu TPU for AMS, 95A HF, 95A or 90A; raise/lower wall loops & Gyroid % to dial exact softness!"},
    "proc_024_1_solid_boxes": {"desc": "Rigid, tidy boxes & enclosures: 3 walls 0.45 mm, Gyroid 15%, 4 top layers (0.96 mm), 140 mm/s.", "watch_out": "Great balance of rigidity and speed for larger functional projects."},
    "proc_024_2_gridfinity": {"desc": "Lightning-fast Gridfinity bins & organizers: 2 wider walls (0.45/0.48), Crosshatch 12%, 4 top layers, 190 mm/s.", "watch_out": "~35% faster than 0.20 mm Standard with crisp, stiff bin walls."},
    "proc_024_3_petg_func": {"desc": "Faster clean PETG for larger parts: 3 walls 0.45 mm, Gyroid 15%, avoid crossing walls, slow overhangs, 125 mm/s.", "watch_out": "Saves ~25% time vs 0.20 mm PETG while staying string- and blob-free!"},
    "proc_024_4_strong": {"desc": "Large structural parts: 4 thick walls (1.8 mm!), Gyroid 25%, 5 top layers (1.2 mm), 130 mm/s.", "watch_out": "Faster than heavy-duty 0.20 mm thanks to thicker layers, very strong in PETG/PLA+."},
    "proc_024_5_lightning": {"desc": "Saves filament & time on large decor/covers: 2 walls 0.46 mm, Lightning 15%, 4 top layers, 210 mm/s.", "watch_out": "Uses minimal internal plastic (infill grows only under roofs) — not for heavy loads."},
    "proc_028_1_solid_fast": {"desc": "Thick yet solid 0.28 mm layer (70% nozzle): 3 walls 0.46 mm, Gyroid 15%, 3 top layers (0.84 mm), 160 mm/s.", "watch_out": "Very strong and quick for large simple geometry (stands, brackets, big boxes)."},
    "proc_028_2_strong_brackets": {"desc": "Fastest profile for thick brackets & mounts: 4 walls 0.46 mm (1.84 mm!), Gyroid 25%, 4 top layers, 145 mm/s.", "watch_out": "Thicker layers fuse harder thermally — great for functional PLA+ & PETG parts!"},
    "proc_028_3_proto_sealed": {"desc": "2 walls 0.46 mm (no gaps on overhangs!), Lightning 15%, 3 top layers, 200 mm/s — ~50% faster than 0.20 mm!", "watch_out": "Visible layer lines (for fit checks & prototypes); not for heavy mechanical loads."},
    "proc_028_4_turbo_draft": {"desc": "Fastest sealed 0.4 mm profile: 0.28 mm, 2 walls 0.46 mm, Lightning 12%, 3 top layers, 190 mm/s (26 mm³/s cap), 7500 accel.", "watch_out": "Quick fit-check prototypes in PLA Basic/HS only — for PETG use [1/5] or 0.20mm [3/7]."},
    "proc_028_5_vase_mode": {"desc": "Seamless Vase Mode (spiral_mode=1): one THICK watertight 0.65 mm wall, 4 bottom layers, 0% infill, smooth 80 mm/s!", "watch_out": "Single-perimeter vase models ONLY (no separate pillars or closed roofs)!"},
    # --- 0.2 mm (30) ---
    "proc_n02_006_1_miniatures": {"desc": "Near-resin quality: 0.06 mm, Scarf Seam, 4 walls 0.20 mm, 10 top layers (0.60 mm), 40 mm/s, 2000 accel.", "watch_out": "Very long print time; pure PLA Basic/Matte only (NEVER CF/Wood/Glow on 0.2 mm nozzle!)."},
    "proc_n02_006_2_micro_text": {"desc": "Razor-sharp micro text, keycaps & multicolor logos: Arachne 0.20 mm, 4 walls, 50 mm/s, zero ringing (2000 accel).", "watch_out": "Ideal for flat/vertical legends and sub-1 mm details."},
    "proc_n02_006_3_lithophanes": {"desc": "Photographic HD lithophanes: 10 walls (100% solid plastic for even backlighting!), 45 mm/s, soft 2000 mm/s².", "watch_out": "Orient lithophane along the Y axis (prevents thin-wall wobble on bed slingers!) and add 5 mm Brim."},
    "proc_n02_006_4_silk_jewelry": {"desc": "Mirror-gloss jewelry & coins in PLA Silk: steady slow 35 mm/s outer walls + aligned back seam.", "watch_out": "Use fresh dry PLA Silk — steady speed produces uniform metallic shine without matte bands."},
    "proc_n02_006_5_daily_fine": {"desc": "Everyday ultra-fine 0.06 mm: 3 walls 0.22 mm, 9 top layers, Gyroid 15%, 70 mm/s — crisp & reasonable time.", "watch_out": "Good balance of speed and invisible layer lines for tiny parts."},
    "proc_n02_006_6_fast_fine": {"desc": "Fastest 0.06 mm: Crosshatch 12%, 3 walls 0.22 mm, 8 top layers, 95 mm/s — saves ~25% time!", "watch_out": "Dry PLA Basic/HS only — for intricate micro overhangs pick [1/6]."},
    "proc_n02_008_1_figurines": {"desc": "Gold standard for D&D / Warhammer miniatures: 0.08 mm, Scarf Seam, 4 walls 0.21 mm, 8 top layers, 50 mm/s, Tree Slim.", "watch_out": "Delivers 95% of 0.06 mm quality in ~30% less print time!"},
    "proc_n02_008_2_gears": {"desc": "Micro gears, M2/M3 threads & watch/RC parts: +0.03 mm hole comp, 4 walls, Gyroid 25%, 55 mm/s.", "watch_out": "Holes stay dimensionally accurate without reaming — great for tiny mechanisms."},
    "proc_n02_008_3_silk_matte": {"desc": "Silky walls with zero gloss bands: steady 45 mm/s outer wall, aligned seam, 3 walls, 7 top layers.", "watch_out": "Great for PLA Silk & Matte — consistent texture from bottom to top."},
    "proc_n02_008_4_daily_opt": {"desc": "Best daily profile for 0.2 mm nozzle: 3 walls 0.22 mm, Gyroid 15%, 7 top layers, 80 mm/s — ideal balance.", "watch_out": "Universal go-to profile for most fine PLA Basic & Matte prints."},
    "proc_n02_008_5_ironed_badges": {"desc": "Top Ironing (15% flow, 25 mm/s, 0.08 mm) — glass-smooth flat tokens, keychains & plaques!", "watch_out": "Use on flat-topped models (plaques, tokens, coins) — disable ironing on sculptures."},
    "proc_n02_008_6_fast_opt": {"desc": "Faster 0.08 mm: Crosshatch 12%, 3 walls 0.22 mm, 7 top layers, 110 mm/s — clean and ~20% faster.", "watch_out": "For PLA Basic/HS — for fragile figurines with thin swords prefer [1/6]."},
    "proc_n02_010_1_ultra_quiet": {"desc": "Quiet overnight 0.2 mm print: 55 mm/s, gentle 2500 accel, 3 walls, Gyroid 15%, 6 top layers.", "watch_out": "Very low motor noise and spotless uniform walls — ideal for night runs."},
    "proc_n02_010_2_daily_gold": {"desc": "0.10 mm gold standard for 0.2 mm nozzle: 3 walls 0.22 mm, Gyroid 15%, 6 top layers (0.60 mm), 90 mm/s.", "watch_out": "Most versatile starter profile for 0.2 mm — sharp detail and sensible speed."},
    "proc_n02_010_3_petg_clean": {"desc": "Clean PETG on 0.2 mm nozzle: avoid crossing walls, 4 walls, Gyroid 15%, slow bridges/overhangs, 65 mm/s.", "watch_out": "Always dry PETG before printing on 0.2 mm — moisture clogs thin nozzles fast!"},
    "proc_n02_010_4_ironed_top": {"desc": "Ironed smooth plaques & keychains (15% flow, 25 mm/s, 0.08 mm) — 7 top layers, 75 mm/s.", "watch_out": "Awesome for text keychains, 3D business cards, and board-game tokens."},
    "proc_n02_010_5_strong_micro": {"desc": "Strong micro mechanical parts: 5 walls (~1.1 mm solid!), 7 top/bottom layers, Gyroid 25%, 75 mm/s.", "watch_out": "With 0.2 mm nozzle, 5 walls gives real rigidity — ideal for clips and mini mounts."},
    "proc_n02_010_6_fast_express": {"desc": "Fast 0.10 mm: Crosshatch 12%, 3 walls 0.23 mm, 6 top layers, 120 mm/s, 5500 accel.", "watch_out": "~25% faster than factory 0.10 mm Standard with crisp details."},
    "proc_n02_012_1_clean_day": {"desc": "Faster clean 0.12 mm details on 0.2 mm nozzle: 3 walls 0.22 mm, Gyroid 15%, 6 top layers, 95 mm/s.", "watch_out": "Still much sharper XY corners than 0.12 mm on a 0.4 mm nozzle, and way faster than 0.08 mm!"},
    "proc_n02_012_2_micro_cases": {"desc": "Small electronics cases & dividers: 3 walls 0.23 mm, Crosshatch 12%, 5 top layers, 115 mm/s.", "watch_out": "Ultra-thin internal dividers print razor-sharp via Arachne + 0.2 mm nozzle."},
    "proc_n02_012_3_petg_func": {"desc": "Functional clean 0.12 mm PETG: 4 walls, Gyroid 15%, avoid crossing walls, calm 70 mm/s.", "watch_out": "String-free tiny clips and brackets — be sure PETG is thoroughly dry."},
    "proc_n02_012_4_heavy_clips": {"desc": "Heavy-duty micro parts: 6 walls (~1.4 mm!), Gyroid 30%, 6 top/bottom layers, 80 mm/s.", "watch_out": "For tiny precision parts that must not snap (springs, clips, micro gears)."},
    "proc_n02_012_5_lightning": {"desc": "Lightweight decor & figures without heavy infill: 3 walls 0.23 mm, Lightning 15%, 6 top layers, 125 mm/s.", "watch_out": "Minimal filament use and faster prints — decor & prototypes only, not load-bearing."},
    "proc_n02_012_6_fast_draft": {"desc": "Quick draft with crisp XY detail: 2 wider walls 0.24 mm, Crosshatch 12%, 5 top layers, 130 mm/s.", "watch_out": "Handy for fast fit checks on micro models without swapping back to a 0.4 mm nozzle."},
    "proc_n02_014_1_solid_fast": {"desc": "Max safe layer height for 0.2 mm nozzle (70%): 3 walls 0.23 mm, Gyroid 15%, 5 top layers, 100 mm/s.", "watch_out": "Best speed-to-precision ratio when keeping the 0.2 mm nozzle mounted."},
    "proc_n02_014_2_strong_brackets": {"desc": "Strong fast micro brackets: 5 walls 0.23 mm, Gyroid 25%, 5 top/bottom layers, 85 mm/s.", "watch_out": "Thicker 0.14 mm layers bond stronger along Z than 0.06 mm!"},
    "proc_n02_014_3_proto_sealed": {"desc": "Fast sealed micro prototype: 3 walls 0.23 mm, Lightning 15%, 5 top layers, 125 mm/s.", "watch_out": "Zero top/side pinholes and ~2× faster than 0.08 mm."},
    "proc_n02_014_4_turbo_draft": {"desc": "Fastest test print on 0.2 mm nozzle: 2 walls 0.24 mm, Lightning 12%, 5 top layers, 135 mm/s, 6200 accel.", "watch_out": "Quick dimensional checks in PLA Basic/HS only."},
    "proc_n02_014_5_ironed_tags": {"desc": "Fast flat keychains & tags with ironed top (15%, 25 mm/s, 0.08 mm) — 3 walls, 5 top layers.", "watch_out": "Great combo: quick 0.14 mm base + mirror-smooth ironed top text."},
    "proc_n02_014_6_vase_mode": {"desc": "Seamless Vase Mode on 0.2 mm (spiral_mode=1): reinforced 0.32 mm wall, 5 bottom layers, 0% infill, 45 mm/s.", "watch_out": "Single-perimeter mini vases/shades without closed tops ONLY!"},
    # --- 0.6 mm (30) ---
    "proc_n06_018_1_showroom": {"desc": "Best visual quality on 0.6 mm nozzle: 0.18 mm, Scarf Seam, 3 walls 0.60 mm (1.8 mm!), 5 top layers, 80 mm/s.", "watch_out": "Layers almost as smooth as 0.4 mm with far greater stiffness and speed."},
    "proc_n06_018_2_silk_matte": {"desc": "Steady 60 mm/s outer wall + aligned seam — uniform PLA Silk gloss & clean Matte on 0.6 mm!", "watch_out": "Prevents matte/gloss banding on larger vases and decor."},
    "proc_n06_018_3_daily_fine": {"desc": "Everyday fine 0.18 mm on 0.6 mm nozzle: 2 solid walls (1.24 mm!), Gyroid 15%, 5 top layers, 120 mm/s.", "watch_out": "Great 0.20 mm replacement — even 2 walls are a sturdy 1.24 mm thick!"},
    "proc_n06_018_4_precision": {"desc": "Accurate mechanical parts on 0.6 mm: +0.05 mm hole comp, 3 walls (1.8 mm!), Gyroid 25%, 95 mm/s.", "watch_out": "Keeps M3–M6 screw and bearing holes accurate despite the wider 0.6 mm extrusion."},
    "proc_n06_018_5_composites": {"desc": "Tuned for PLA-CF, PETG-CF, Wood, Marble & Glow: wide 0.65 mm line, steady 85 mm/s, 3 walls — zero clogs!", "watch_out": "Use a Hardened Steel 0.6 mm nozzle for CF and Glow to prevent abrasive wear."},
    "proc_n06_018_6_fast_fine": {"desc": "Fast aesthetic 0.18 mm: 2 walls 0.62 mm, Crosshatch 12%, 5 top layers, 155 mm/s, 7000 accel.", "watch_out": "For PLA Basic/HS — fast large models with discreet layer lines."},
    "proc_n06_020_1_daily_gold": {"desc": "0.20 mm sweet spot on 0.6 mm nozzle: looks as smooth as 0.4 mm at ~45% faster speed! 2 walls (1.26 mm!), Gyroid 15%, 5 top layers (1.0 mm), Arachne.", "watch_out": "Best everyday 0.6 mm profile — combines 0.20 mm visual smoothness with 0.6 mm speed & wall strength (PLA Basic/Matte/HS)."},
    "proc_n06_020_2_petg_tpu_clean": {"desc": "Clean 0.20 mm for PETG & Bambu TPU on 0.6 mm nozzle: avoid crossing walls (reduce_crossing_wall=1), steady 90/130 mm/s, 2 walls, Gyroid 15%.", "watch_out": "Zero stringing on PETG and clog-free TPU while keeping crisp 0.20 mm layer lines!"},
    "proc_n06_020_3_strong_cf": {"desc": "Strong structural & composite parts (PLA-CF, PETG-CF, Wood, Glow) at 0.20 mm: 3 walls (~1.9 mm!), Gyroid 25%, +0.04 mm hole comp, 105 mm/s.", "watch_out": "Eliminates 0.4 mm fiber clogs while keeping clean 0.20 mm finish & hole accuracy (use hardened steel 0.6 mm for CF/Glow)."},
    "proc_n06_024_1_ultra_quiet": {"desc": "Quiet overnight 0.6 mm print: 75 mm/s, soft 3200 accel, 3 walls, Gyroid 15%, 4 top layers.", "watch_out": "Whisper-quiet and vibration-free, yet still faster than standard 0.20 mm on 0.4 mm!"},
    "proc_n06_024_2_daily_opt": {"desc": "Sweet spot for 0.6 mm nozzle: 2 walls 0.62 mm (1.24 mm), Gyroid 15%, 4 top layers, 125 mm/s.", "watch_out": "Best everyday choice for most functional 0.6 mm prints."},
    "proc_n06_024_3_petg_clean": {"desc": "Clean PETG on 0.6 mm nozzle: avoid crossing walls, 3 walls, Gyroid 15%, slow bridges/overhangs, 95 mm/s.", "watch_out": "PETG loves a 0.6 mm nozzle — stronger layer fusion and zero clogging!"},
    "proc_n06_024_4_ironed_top": {"desc": "Top Ironing on 0.6 mm (18% flow, 40 mm/s, 0.22 mm spacing) — glass-flat top despite wide nozzle!", "watch_out": "Great for coasters, lids, organizers, and large flat signs."},
    "proc_n06_024_5_heavy_duty": {"desc": "Strong structural parts: 3 thick walls (~1.9 mm!), 5 top/bottom layers, Gyroid 25%, 100 mm/s.", "watch_out": "3 walls on 0.6 mm are thicker and better fused than 4 walls on 0.4 mm!"},
    "proc_n06_024_6_fast_opt": {"desc": "Fast 0.24 mm: 2 walls 0.64 mm, Crosshatch 12%, 4 top layers, 160 mm/s, 7200 accel.", "watch_out": "Speed automatically capped by filament max volumetric flow (no clogs!)."},
    "proc_n06_030_1_daily_gold": {"desc": "Classic 0.30 mm sweet spot for 0.6 mm (50% nozzle): 2 walls 0.62 mm, Gyroid 15%, 4 top layers, 120 mm/s.", "watch_out": "Ideal for everyday bins, mounts & prototypes — ~45% faster than 0.4 mm!"},
    "proc_n06_030_2_gridfinity": {"desc": "King of Gridfinity bins & organizers: 2 thick walls 0.65 mm (1.3 mm!), Crosshatch 10%, 3 top layers, 150 mm/s.", "watch_out": "Bins come out store-bought rigid in half the print time of a 0.4 mm nozzle!"},
    "proc_n06_030_3_petg_func": {"desc": "Clean, tough functional PETG parts: 3 walls 0.62 mm, Gyroid 15%, avoid crossing walls, 90 mm/s.", "watch_out": "Great for garage hooks, bike accessories, and heat-resistant mounts."},
    "proc_n06_030_4_composite": {"desc": "Safe composite profile for PLA-CF, PETG-CF, Wood & Marble: 3 walls 0.66 mm, Gyroid 20%, calm 85 mm/s — zero clogs!", "watch_out": "Hardened Steel 0.6 mm nozzle recommended for carbon fiber and Glow."},
    "proc_n06_030_5_extreme_armor": {"desc": "Mechanical tank: 5 walls (~3.1 mm solid armor!), 5 top/bottom layers (1.5 mm), Gyroid 35%, 85 mm/s!", "watch_out": "Indestructible tool holders, workshop mounts, and heavy brackets."},
    "proc_n06_030_6_fast_express": {"desc": "Express watertight 0.30 mm: 2 walls 0.64 mm, Crosshatch 12%, 4 top layers, 165 mm/s, 7500 accel.", "watch_out": "Long straights smoothly self-limit to the filament's safe max volumetric flow."},
    "proc_n06_036_1_solid_boxes": {"desc": "Stiff boxes & enclosures: 3 walls 0.64 mm (1.9 mm!), Gyroid 15%, 3 top layers (1.08 mm), 110 mm/s.", "watch_out": "Very fast and rigid for large functional enclosures."},
    "proc_n06_036_2_organizers": {"desc": "Rapid drawer trays & bins: 2 walls 0.65 mm, Crosshatch 10%, 3 top layers, 145 mm/s.", "watch_out": "Ideal for bigger organizers where 0.36 mm layer texture is totally fine."},
    "proc_n06_036_3_petg_heavy": {"desc": "Thick clean technical PETG: 3 walls 0.64 mm, Gyroid 15%, avoid crossing walls, calm 80 mm/s.", "watch_out": "High cross-section (0.36 × 0.64 mm) keeps speed safe for glossy, solid PETG welds."},
    "proc_n06_036_4_heavy_brackets": {"desc": "Thick brackets & gussets: 4 walls (~2.6 mm!), Gyroid 25%, 4 top/bottom layers, 95 mm/s.", "watch_out": "Huge layer bonding strength from heavy thermal mass per extrusion."},
    "proc_n06_036_5_ironed_trays": {"desc": "Express trays & lids with smooth ironed top (18%, 40 mm/s, 0.22 mm) — 3 top layers, 110 mm/s.", "watch_out": "Sides fly at 0.36 mm while flat tops get an elegant satin finish."},
    "proc_n06_036_6_lightning": {"desc": "Lightweight large covers & props: 2 walls 0.65 mm, Lightning 12%, 3 top layers, 155 mm/s.", "watch_out": "Minimal plastic inside and huge time savings on large footprints."},
    "proc_n06_042_1_solid_fast": {"desc": "Max safe layer height on 0.6 mm (70%): 2 walls 0.66 mm, Gyroid 15%, 3 top layers, 105 mm/s.", "watch_out": "High flow — set PLA Basic to 225–230°C so the hotend keeps a uniform gloss."},
    "proc_n06_042_2_strong_brackets": {"desc": "Rapid heavy brackets: 3 walls 0.66 mm (~2.0 mm!), Gyroid 25%, 3 top/bottom layers, 90 mm/s.", "watch_out": "Massive inter-layer weld — great for workshop mounts in PLA+ and PETG."},
    "proc_n06_042_3_proto_sealed": {"desc": "Ultra-fast sealed prototype: 2 walls 0.66 mm, Lightning 15%, 3 top layers, 130 mm/s.", "watch_out": "Chunky layers, 100% sealed and 2.5× faster than 0.20 mm on a 0.4 mm nozzle!"},
    "proc_n06_042_4_turbo_draft": {"desc": "Extreme-speed fit test on 0.6 mm: 2 walls 0.66 mm, Lightning 10%, 3 top layers, 155 mm/s, 7500 accel.", "watch_out": "Quick PLA Basic/HS test prints only — not for PETG."},
    "proc_n06_042_5_rugged_tpu": {"desc": "Flexible bumpers, feet & TPU/PETG parts: steady 60 mm/s, 3 walls, Gyroid 20%, avoid crossing walls.", "watch_out": "TPU prints clog-free on 0.6 mm with rugged thick walls (feed TPU externally, never AMS Lite!)."},
    "proc_n06_042_6_vase_mode": {"desc": "Watertight Vase Mode (spiral_mode=1): one THICK 0.95 mm seamless wall, 4 bottom layers, 0% infill, 55 mm/s!", "watch_out": "Single-perimeter vases, planters & lampshades ONLY — 0.95 mm wall is stiff and watertight!"},
    # --- 0.8 mm (30) ---
    "proc_n08_024_1_display": {"desc": "Cleanest finish on 0.8 mm nozzle: 0.24 mm, Scarf Seam, 2 massive 0.80 mm walls (1.6 mm!), 4 top layers, 70 mm/s.", "watch_out": "Low 0.24 mm layer height hides stair-stepping while 0.8 mm still prints super fast."},
    "proc_n08_024_2_silk_decor": {"desc": "Large glossy PLA Silk decor: steady calm 55 mm/s outer wall + aligned back seam.", "watch_out": "Steady extrusion on 0.8 mm yields a deep, luxurious gloss with zero dull bands."},
    "proc_n08_024_3_daily_fine": {"desc": "Everyday aesthetic 0.24 mm on 0.8 mm: 2 walls 0.82 mm (1.64 mm!), Gyroid 15%, 4 top layers, 95 mm/s.", "watch_out": "Great balance of smoothness and strength for large prints."},
    "proc_n08_024_4_ironed_panels": {"desc": "Ironed flat panels, lids & stands (20%, 45 mm/s, 0.30 mm) — 5 top layers, 85 mm/s.", "watch_out": "Ironing with 0.8 mm flattens huge surfaces in a fraction of 0.4 mm time!"},
    "proc_n08_024_5_composites": {"desc": "Zero clog risk with Wood, Glitter, Marble & CF filaments: 0.85 mm line, 75 mm/s, 2 walls.", "watch_out": "0.8 mm passes filled filaments effortlessly — use Hardened Steel for CF/Glow."},
    "proc_n08_024_6_fast_fine": {"desc": "Fast 0.24 mm: 2 walls 0.84 mm, Crosshatch 12%, 4 top layers, 120 mm/s, 6000 accel.", "watch_out": "Speed stays automatically within A1 mini hotend flow limits."},
    "proc_n08_032_1_ultra_quiet": {"desc": "Quiet overnight 0.8 mm print: 60 mm/s, gentle 2800 accel, 2 walls (1.64 mm), Gyroid 15%, 4 top layers.", "watch_out": "Nearly silent, yet still finishes a giant organizer in ~2 hours!"},
    "proc_n08_032_2_daily_opt": {"desc": "Most balanced 0.32 mm profile for 0.8 mm: 2 walls 0.82 mm, Gyroid 15%, 4 top layers (1.28 mm), 90 mm/s.", "watch_out": "Great daily quality-to-speed balance on 0.8 mm."},
    "proc_n08_032_3_petg_clean": {"desc": "Clean heavy-duty PETG on 0.8 mm: 2 walls 0.84 mm (1.68 mm!), Gyroid 15%, avoid crossing walls, calm 65 mm/s.", "watch_out": "Steady speed delivers crystal-clean glossy PETG layers with zero bubbles."},
    "proc_n08_032_4_ironed_trays": {"desc": "Trays, coasters & lids with top ironing (20%, 45 mm/s, 0.30 mm) — 4 top layers, 80 mm/s.", "watch_out": "Express walls + tabletop-smooth ironed top surface."},
    "proc_n08_032_5_heavy_duty": {"desc": "Heavy structural parts: 3 walls (~2.5 mm solid!), 4 top/bottom layers, Gyroid 25%, 75 mm/s.", "watch_out": "3 walls from a 0.8 mm nozzle rival injection-molded strength!"},
    "proc_n08_032_6_fast_opt": {"desc": "Fast 0.32 mm: 2 walls 0.84 mm, Crosshatch 12%, 4 top layers, 115 mm/s, 6000 accel.", "watch_out": "Ideal for fast boxes & organizers in dry PLA Basic/HS."},
    "proc_n08_040_1_daily_gold": {"desc": "0.40 mm gold standard for 0.8 mm (50% nozzle!): 2 walls 0.84 mm, Gyroid 15%, 3 top layers (1.20 mm), 80 mm/s.", "watch_out": "Best sweet spot for 0.8 mm — peak reliability, massive strength & great speed!"},
    "proc_n08_040_2_gridfinity": {"desc": "Blazing-fast Gridfinity bins & trays: 2 walls 0.84 mm (1.68 mm!), Crosshatch 10%, 3 top layers, 100 mm/s.", "watch_out": "A bin that takes 3 hours on 0.4 mm finishes in ~1 hour and feels tank-tough!"},
    "proc_n08_040_3_petg_func": {"desc": "Thick functional PETG parts: 2 walls 0.84 mm, Gyroid 15%, avoid crossing walls, calm 55 mm/s.", "watch_out": "0.40 × 0.84 mm cross-section matches PETG's 14–18 mm³/s melt limit cleanly at 55 mm/s!"},
    "proc_n08_040_4_extreme_armor": {"desc": "Industrial armor: 4 walls (~3.4 mm solid plastic!), 4 top/bottom layers (1.6 mm), Gyroid 35%, 65 mm/s!", "watch_out": "Built for heavy tool mounts, machine bases, hooks & structural brackets."},
    "proc_n08_040_5_rugged_tpu": {"desc": "Tough bumpers, RC tires & feet in TPU 95A: steady 45 mm/s, 2 walls 0.85 mm, Gyroid 20%, avoid crossing walls.", "watch_out": "Feed TPU from external spool holder (not AMS Lite) — 0.8 mm eliminates TPU buckling!"},
    "proc_n08_040_6_fast_express": {"desc": "Express 0.40 mm: 2 walls 0.85 mm, Crosshatch 12%, 3 top layers, 110 mm/s, 6000 accel.", "watch_out": "Run PLA Basic at 228–232°C so the hotend keeps up with peak flow!"},
    "proc_n08_048_1_solid_boxes": {"desc": "Solid large boxes & enclosures: 2 thick walls 0.85 mm (1.7 mm!), Gyroid 15%, 3 top layers, 70 mm/s.", "watch_out": "At 0.48 × 0.85 mm, 70 mm/s hits ~24 mm³/s — tuned right for A1 mini hotend flow!"},
    "proc_n08_048_2_organizers": {"desc": "Fast large organizers & bins: 2 walls 0.85 mm, Crosshatch 10%, 3 top layers, 85 mm/s.", "watch_out": "Bambu Studio enforces max volumetric speed automatically — zero extruder skipping."},
    "proc_n08_048_3_petg_thick": {"desc": "Thick technical 0.48 mm PETG: 2 walls 0.85 mm, Gyroid 15%, avoid crossing walls, calm 45 mm/s.", "watch_out": "Low 45 mm/s guarantees full melting of thick PETG beads with zero dull under-extrusion!"},
    "proc_n08_048_4_heavy_mounts": {"desc": "Heavy mounts & bases: 3 walls (~2.6 mm!), Gyroid 25%, 3 top/bottom layers, 60 mm/s.", "watch_out": "Enormous layer fusion — ideal for workshop mounts and large brackets."},
    "proc_n08_048_5_lightning": {"desc": "Large lightweight props & mockups: 2 walls 0.85 mm, Lightning 12%, 3 top layers, 90 mm/s.", "watch_out": "Minimal weight and record speed on big enclosures and decor."},
    "proc_n08_048_6_vase_mode": {"desc": "Seamless Vase Mode (spiral_mode=1): one massive watertight 1.05 mm wall, 3 bottom layers, 0% infill, 40 mm/s!", "watch_out": "Single-perimeter vases, planters & shades ONLY — 1.05 mm wall feels ceramic-stiff!"},
    "proc_n08_056_1_solid_fast": {"desc": "Max safe layer height for 0.8 mm (70%): 2 walls 0.86 mm, Gyroid 15%, 3 top layers (1.68 mm), 60 mm/s.", "watch_out": "Set PLA Basic to 230°C for smooth, strong melting on such a wide bead!"},
    "proc_n08_056_2_mega_brackets": {"desc": "Mega-strong large brackets in record time: 3 walls 0.86 mm (~2.6 mm!), Gyroid 25%, 3 top layers, 52 mm/s.", "watch_out": "0.56 mm layers + 3 walls yield extreme resistance to snapping."},
    "proc_n08_056_3_proto_sealed": {"desc": "Blazing-fast big prototype: 2 walls 0.86 mm, Lightning 12%, 3 top layers, 75 mm/s.", "watch_out": "Watertight and 3× faster than 0.20 mm on a 0.4 mm nozzle — ideal for size fit checks!"},
    "proc_n08_056_4_turbo_draft": {"desc": "Absolute speed record for A1 mini: 0.56 mm, 2 walls 0.86 mm, Lightning 10%, 3 top layers (1.68 mm), ~65 mm/s flow-balanced.", "watch_out": "Rapid fit-check prototypes in PLA Basic/HS @ 230–235°C only."},
    "proc_n08_056_5_planters": {"desc": "Stylish thick ceramic-textured planters & lampshades: 2 walls 0.88 mm (1.76 mm), 3 bottoms, 55 mm/s, aligned seam.", "watch_out": "Bold 0.56 mm ribbing looks genuinely designer on PLA Matte pots and lamps!"},
    "proc_n08_056_6_vase_mode": {"desc": "Armored Vase Mode (spiral_mode=1): one MASSIVE 1.10 mm watertight seamless wall, 3 bottom layers, 35 mm/s!", "watch_out": "Single-perimeter pots, vases & shades ONLY — 100% watertight and prints in minutes!"},
    # --- Tree Support Anti-Knock (4 dedicated profiles) ---
    "proc_012_6_tree_antiknock": {"desc": "Anti-knock figurine profile with reinforced tree supports: Tree Strong, 2 branch walls, 8 mm tree brim, Gyroid infill, avoid crossing walls, 75 mm/s support speed & calm 320 mm/s travel.", "watch_out": "Wash PEI with warm dish soap and pair with 0.6 mm Spiral Lift Z-Hop in the Wizard to eliminate snapped branches!"},
    "proc_016_6_tree_antiknock": {"desc": "Balanced high-detail anti-knock profile for tall overhangs & sculptures: Tree Strong (2 walls, 3 mm branches, 8 mm brim), Gyroid 15%, avoid crossing walls, 80 mm/s supports.", "watch_out": "On A1 / A1 mini bedslingers, align tall narrow models along the Y-axis and pair with 0.6 mm Spiral Lift Z-Hop."},
    "proc_020_9_tree_antiknock": {"desc": "Daily anti-knock profile for bedslinger tree supports: Tree Strong (2 walls, 3 mm diameter, 8 mm brim), non-crossing Gyroid, avoid crossing walls, 85 mm/s supports, clean 0.22 mm top Z-distance.", "watch_out": "Fixes 95% of broken/knocked-over tree supports; disable Aux fan for PLA/PETG and dry moist filament!"},
    "proc_n02_008_7_tree_antiknock": {"desc": "28–32 mm tabletop miniatures with reinforced tree supports: Tree Strong (2 walls, 2.0 mm branches, 6 mm brim), Gyroid, avoid crossing walls, gentle 55 mm/s support speed.", "watch_out": "Clean dry PLA Basic/Matte only on 0.2 mm nozzle + 0.3–0.4 mm Spiral Lift Z-Hop."},
}


def translate_badge_en(badge: str) -> str:
    return BADGE_EN.get(badge, badge)


def enrich_preset_en(item: Dict[str, Any]) -> Dict[str, Any]:
    pid = str(item.get("id", ""))
    en = PRESET_EN.get(pid, {})
    name_en = en.get("name") or str(item.get("name", ""))
    short_en = en.get("short_desc") or str(item.get("short_desc", ""))
    watch_en = en.get("watch_out") or str(item.get("watch_out", ""))
    details_en = en.get("details")
    if not details_en:
        parts = [short_en]
        if watch_en:
            parts.append(f"Note: {watch_en}")
        details_en = "\n\n".join(p for p in parts if p)
    item["name_en"] = name_en
    item["short_desc_en"] = short_en
    item["watch_out_en"] = watch_en
    item["details_en"] = details_en
    item["badge_en"] = translate_badge_en(str(item.get("badge", "")))
    return item


def enrich_process_en(item: Dict[str, Any]) -> Dict[str, Any]:
    pid = str(item.get("id", ""))
    en = PROCESS_EN.get(pid, {})
    item["desc_en"] = en.get("desc") or str(item.get("desc", ""))
    item["watch_out_en"] = en.get("watch_out") or str(item.get("watch_out", ""))
    return item


def enrich_melody_en(item: Dict[str, Any]) -> Dict[str, Any]:
    key = str(item.get("key", ""))
    en = MELODY_EN.get(key, {})
    item["label_en"] = en.get("label") or str(item.get("label", ""))
    item["desc_en"] = en.get("desc") or str(item.get("desc", ""))
    item["watch_out_en"] = en.get("watch_out") or str(item.get("watch_out", ""))
    return item
