"""
Bambu Lab A1 / A1 mini M1006 Jukebox Melody Library + PC Audio Preview (winsound).

Bambu Lab A1 / A1 mini uses proprietary M1006 syntax for its built-in buzzer/speaker:
  M1006 S1
  M1006 A<note> B<dur> L<vol> C<note> D<dur> M<vol> E<note> F<dur> N<vol>
  M1006 W

Note mapping verified against Bambu's factory A1 mini songs:
  note == 0 -> rest (silence)
  MIDI pitch = note + 24   (e.g. A45 = A4 = 440 Hz, A48 = C5 = 523 Hz, A52 = E5 = 659 Hz)
  duration   = dur * 10 ms (10 ms per unit on A1 / A1 mini, e.g. B10 = 100 ms, B20 = 200 ms)
"""
from __future__ import annotations

import threading
import time
from typing import Dict, List, Tuple

# Note constants (Bambu M1006 A/C/E values = MIDI - 24)
R = 0
C4, CS4, D4, DS4, E4, F4, FS4, G4, GS4, A4, AS4, B4 = 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47
C5, CS5, D5, DS5, E5, F5, FS5, G5, GS5, A5, AS5, B5 = 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59
C6, CS6, D6, DS6, E6, F6, FS6, G6 = 60, 61, 62, 63, 64, 65, 66, 67

# Each melody: key -> {label, icon, desc, watch_out, notes: [(note, dur_10ms_units, vol), ...]}
MELODY_SPECS: Dict[str, Dict] = {
    "short_beep": {
        "label": "Krótkie 'Pip' (0.3s)",
        "icon": "🔉",
        "desc": "Jedno krótkie, kulturalne piknięcie (0.2s) zamiast fabrycznej 5-sekundowej fanfary Bambu.",
        "watch_out": "Bardzo dyskretne — idealne do biura lub pokoju dziennego, bez zbędnego hałasu.",
        "notes": [(E5, 20, 90)],
    },
    "triple_alert": {
        "label": "Potrójne 'Pip-Pip-Pip'",
        "icon": "🔔",
        "desc": "Trzy wyraźne, rytmiczne piknięcia z podbitym finałem — dobrze słyszalne z drugiego pokoju.",
        "watch_out": "Krótkie (~1s), wyraźne i nie irytuje tak jak długa muzyczka.",
        "notes": [(E5, 16, 100), (R, 10, 0), (E5, 16, 100), (R, 10, 0), (G5, 24, 100)],
    },
    "zen_gong": {
        "label": "Cichy 'Zen Gong' (spokojny)",
        "icon": "🧘",
        "desc": "Miękki, niski, relaksujący dwudźwięk (55% głośności) jak tybetański gong — przyjemny wieczorem.",
        "watch_out": "Celowo przyciszony (L55), więc z innego pokoju za zamkniętymi drzwiami może być cichy.",
        "notes": [(C4, 36, 55), (R, 8, 0), (G4, 48, 50), (C5, 60, 45)],
    },
    "mario": {
        "label": "Super Mario Bros",
        "icon": "🍄",
        "desc": "Kultowy motyw otwierający Super Mario Bros (E-E-E-C-E-G-G4) — klasyk wśród drukarzy 3D!",
        "watch_out": "Głośność 100% — na wydruki kończące się o 3 w nocy lepiej wybrać Cisza lub Zen Gong.",
        "notes": [
            (E5, 16, 100), (R, 8, 0), (E5, 16, 100), (R, 16, 0), (E5, 16, 100), (R, 16, 0),
            (C5, 16, 100), (E5, 24, 100), (R, 12, 0), (G5, 28, 100), (R, 28, 0), (G4, 28, 100),
        ],
    },
    "starwars": {
        "label": "Star Wars – Imperial March",
        "icon": "⚔️",
        "desc": "Mroczny marsz Dartha Vadera na zakończenie druku — szczególnie pasuje do czarnych lub technicznych części!",
        "watch_out": "Trwa ok. 3.5 s przy pełnej głośności głośniczka A1 mini.",
        "notes": [
            (A4, 32, 100), (R, 8, 0), (A4, 32, 100), (R, 8, 0), (A4, 32, 100), (R, 8, 0),
            (F4, 24, 100), (C5, 12, 100), (A4, 36, 100),
            (F4, 24, 100), (C5, 12, 100), (A4, 48, 100),
        ],
    },
    "tetris": {
        "label": "Tetris (Korobeiniki)",
        "icon": "🧱",
        "desc": "Energiczna, błyskawicznie rozpoznawalna melodia z klasycznego Tetrisa!",
        "watch_out": "Świetna i skoczna melodia dzienna (~3.5 s).",
        "notes": [
            (E5, 24, 100), (B4, 12, 100), (C5, 12, 100), (D5, 24, 100), (C5, 12, 100), (B4, 12, 100),
            (A4, 24, 100), (A4, 12, 100), (C5, 12, 100), (E5, 24, 100), (D5, 12, 100), (C5, 12, 100),
            (B4, 32, 100), (C5, 12, 100), (D5, 24, 100), (E5, 24, 100), (C5, 24, 100), (A4, 28, 100),
        ],
    },
    "zelda": {
        "label": "Zelda – Secret Found",
        "icon": "🗡️",
        "desc": "Krótki, magiczny dżingiel odkrycia sekretu z The Legend of Zelda — idealny sygnał gotowego wydruku!",
        "watch_out": "Krótki (~1.5 s) i bardzo przyjemny dla ucha, nie męczy nawet przy częstych wydrukach.",
        "notes": [
            (G5, 12, 95), (FS5, 12, 95), (DS5, 12, 95), (A4, 12, 95),
            (GS4, 12, 95), (E5, 12, 95), (GS5, 12, 100), (C6, 32, 100),
        ],
    },
    "nokia": {
        "label": "Nokia Ringtone (Klasyk)",
        "icon": "📱",
        "desc": "Nieśmiertelny dzwonek Nokii (Gran Vals) — każdy w domu od razu odwróci głowę!",
        "watch_out": "Wysokie, bardzo donośne nuty (~2.5 s) — świetnie słychać nawet przez drzwi.",
        "notes": [
            (E6, 12, 100), (D6, 12, 100), (FS5, 24, 100), (GS5, 24, 100),
            (CS6, 12, 100), (B5, 12, 100), (D5, 24, 100), (E5, 24, 100),
            (B5, 12, 100), (A5, 12, 100), (CS5, 24, 100), (E5, 24, 100), (A5, 44, 100),
        ],
    },
    "mission_impossible": {
        "label": "Mission Impossible",
        "icon": "🕵️",
        "desc": "Szpiegowski motyw Mission Impossible — idealny na udane, ryzykowne wydruki bez podpór!",
        "watch_out": "Rytmiczna i wyrazista (~3 s).",
        "notes": [
            (G4, 20, 100), (R, 8, 0), (G4, 20, 100), (R, 8, 0), (AS4, 16, 100), (C5, 16, 100),
            (G4, 20, 100), (R, 8, 0), (G4, 20, 100), (R, 8, 0), (F4, 16, 100), (FS4, 16, 100),
            (G4, 20, 100), (R, 8, 0), (G4, 20, 100), (AS4, 16, 100), (C5, 24, 100),
        ],
    },
    "harry_potter": {
        "label": "Harry Potter (Hedwig's Theme)",
        "icon": "⚡",
        "desc": "Magiczny motyw przewodni z Harry'ego Pottera — świetny klimat przy drukowaniu figurek i gadżetów!",
        "watch_out": "Spokojna, melodyjna sekwencja (~3.5 s) na 90% głośności.",
        "notes": [
            (B4, 16, 90), (E5, 28, 95), (G5, 12, 95), (FS5, 20, 95),
            (E5, 32, 95), (B5, 16, 100), (A5, 40, 95), (FS5, 36, 90),
            (E5, 28, 95), (G5, 12, 95), (FS5, 20, 95), (DS5, 32, 95), (F5, 16, 95), (B4, 44, 90),
        ],
    },
    "pacman": {
        "label": "Pac-Man Start",
        "icon": "🎮",
        "desc": "Kultowy retro dżingiel startowy z automatu Pac-Man — błyskawiczny i pełen energii!",
        "watch_out": "Krótki, żywy arcade'owy sygnał (~2.5 s).",
        "notes": [
            (B4, 10, 100), (B5, 10, 100), (FS5, 10, 100), (DS5, 10, 100), (B5, 10, 100), (FS5, 16, 100), (DS5, 20, 100),
            (C5, 10, 100), (C6, 10, 100), (G5, 10, 100), (E5, 10, 100), (C6, 10, 100), (G5, 16, 100), (E5, 20, 100),
        ],
    },
    "victory_fanfare": {
        "label": "Fanfara Zwycięstwa (FF Victory)",
        "icon": "🏆",
        "desc": "Kultowa fanfara zwycięstwa z Final Fantasy (Ta-ta-ta-TAAA!) — idealna nagroda po długim wydruku!",
        "watch_out": "Wyraźna, triumfalna fanfara (~2.5 s).",
        "notes": [
            (C5, 12, 100), (R, 4, 0), (C5, 12, 100), (R, 4, 0), (C5, 12, 100), (R, 4, 0),
            (C5, 32, 100), (GS4, 28, 100), (AS4, 28, 100), (C5, 20, 100), (R, 6, 0), (AS4, 12, 100), (C5, 44, 100),
        ],
    },
}


def notes_to_m1006(notes: List[Tuple[int, int, int]], volume_pct: int = 100) -> str:
    """Converts (bambu_note, dur_units, vol) list into authentic Bambu Lab M1006 G-code with percentage volume scaling."""
    vp = max(0, min(100, int(volume_pct)))
    lines = ["M17", "M400 S1", "M1006 S1"]
    for note, dur, vol in notes:
        if note > 0:
            v = 0 if vp == 0 else max(1, min(100, round(vol * vp / 100.0)))
        else:
            v = 100
        lines.append(f"M1006 A{note} B{dur} L{v} C{note} D{dur} M{v} E{note} F{dur} N{v}")
    lines.append("M1006 W")
    return "\n".join(lines) + "\n"


def scale_m1006_volume(gcode: str, volume_pct: int) -> str:
    """Scales L/M/N volume parameters on all M1006 note lines (works on BOTH factory Bambu & Jukebox melodies)."""
    import re
    vp = max(0, min(100, int(volume_pct)))
    if vp >= 100:
        return gcode

    def _scale_line(m: re.Match) -> str:
        prefix, rest = m.group(1), m.group(2)
        code, sep, comment = rest.partition(";")
        def _rep(vm: re.Match) -> str:
            letter = vm.group(1)
            orig = int(vm.group(2))
            if orig <= 0:
                return f"{letter}0"
            scaled = 0 if vp == 0 else max(1, min(100, round(orig * vp / 100.0)))
            return f"{letter}{scaled}"
        return prefix + re.sub(r"\b([LMN])(\d+)\b", _rep, code) + sep + comment

    return re.sub(r"^(\s*M1006\s+)(A\d+[^\r\n]*)$", _scale_line, gcode, flags=re.M)


def get_melodies_dict() -> Dict[str, Tuple[str, str]]:
    """Returns {key: (label, m1006_gcode)} compatible with engine.MELODIES."""
    return {k: (sp["label"], notes_to_m1006(sp["notes"])) for k, sp in MELODY_SPECS.items()}


def melody_key_from_label(label: str) -> str:
    """Resolves a Wizard dropdown label (PL or EN) back to a MELODY_SPECS key (or 'factory'/'mute')."""
    if not label:
        return ""
    low = label.lower()
    if "cisza" in low or "mute" in low:
        return "mute"
    if "fabrycz" in low or "factory" in low or "stock" in low:
        return "factory"
    try:
        from . import i18n_en as _i18n_en
        en_map = getattr(_i18n_en, "MELODY_EN", {}) or {}
    except Exception:
        en_map = {}
    for k, sp in MELODY_SPECS.items():
        if sp["label"].lower() in low or k in low:
            return k
        en_lbl = str((en_map.get(k) or {}).get("label") or "").lower()
        if en_lbl and en_lbl in low:
            return k
    return ""


# ---------------------------------------------------------------------------
# Non-blocking PC Audio Preview (Real in-memory PCM WAV via winsound.PlaySound)
# ---------------------------------------------------------------------------

import io
import math
import os
import struct
import tempfile
import wave

_play_lock = threading.Lock()
_wav_file_cache: Dict[str, str] = {}
_WAV_CACHE_MAX = 24


def _bambu_note_to_hz(note: int) -> float:
    midi = note + 24
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def _ensure_melody_wav_file(melody_key: str, volume_pct: int = 100, sample_rate: int = 22050) -> str:
    """Synthesizes a crisp piezo/buzzer-style PCM WAV file in %TEMP% (thread-safe, atomic, bounded cache)."""
    vp = max(5, min(100, int(volume_pct)))
    cache_key = f"{melody_key}_{vp}"
    with _play_lock:
        cached = _wav_file_cache.get(cache_key)
        if cached and os.path.isfile(cached):
            return cached

    spec = MELODY_SPECS[melody_key]
    samples: List[int] = []
    two_pi = 2.0 * math.pi

    for note, dur, vol in spec["notes"]:
        # 1 unit = 10 ms on Bambu Lab A1 / A1 mini (exact 1:1 hardware tempo!)
        n_frames = max(1, int(sample_rate * (dur * 0.010)))
        if note <= 0 or vol <= 0:
            samples.extend([0] * n_frames)
            continue
        freq = _bambu_note_to_hz(note)
        eff_vol = max(5.0, min(100.0, vol * (vp / 100.0)))
        amp = int(11000 * (eff_vol / 100.0))
        fade_in = min(int(sample_rate * 0.004), n_frames // 4)
        fade_out = min(int(sample_rate * 0.015), n_frames // 2)
        for i in range(n_frames):
            t = i / sample_rate
            phase = two_pi * freq * t
            val = 0.78 * math.sin(phase) + 0.22 * math.sin(3.0 * phase)
            env = 1.0
            if fade_in > 0 and i < fade_in:
                env = i / fade_in
            elif fade_out > 0 and i >= n_frames - fade_out:
                env = (n_frames - i) / fade_out
            samples.append(max(-32767, min(32767, int(amp * env * val))))
        samples.extend([0] * int(sample_rate * 0.012))

    tmp_dir = tempfile.gettempdir()
    wav_path = os.path.join(tmp_dir, f"bambu_jukebox_{cache_key}.wav")
    raw_frames = struct.pack(f"<{len(samples)}h", *samples)
    with _play_lock:
        fd, tmp_wav = tempfile.mkstemp(prefix="bambu_jukebox_", suffix=".tmp", dir=tmp_dir)
        os.close(fd)
        try:
            with wave.open(tmp_wav, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(raw_frames)
            os.replace(tmp_wav, wav_path)
        except Exception:
            try:
                os.unlink(tmp_wav)
            except OSError:
                pass
            raise
        _wav_file_cache[cache_key] = wav_path
        while len(_wav_file_cache) > _WAV_CACHE_MAX:
            old_k = next(iter(_wav_file_cache))
            old_p = _wav_file_cache.pop(old_k, None)
            if old_p and old_p != wav_path:
                try:
                    os.unlink(old_p)
                except OSError:
                    pass
    return wav_path


def preview_melody_async(melody_key: str, volume_pct: int = 100) -> bool:
    """Plays the exact melody notes as real PCM WAV audio through Windows default audio output."""
    if melody_key not in MELODY_SPECS:
        return False
    wav_path = _ensure_melody_wav_file(melody_key, volume_pct=volume_pct)
    try:
        import winsound
        with _play_lock:
            # SND_FILENAME | SND_ASYNC plays through normal Windows speakers/headphones/Bluetooth
            # and cleanly interrupts any previously playing melody!
            winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:
        return False


def stop_melody_preview() -> None:
    try:
        import winsound
        with _play_lock:
            winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass
