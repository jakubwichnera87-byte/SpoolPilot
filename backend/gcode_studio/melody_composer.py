"""SpoolPilot G-code Studio v8.4.0 — Custom M1006 Melody Composer & RTTTL Ringtone Importer.

100% additive module — reuses melodies.notes_to_m1006 read-only without modifying melodies.py.
Parses classic Nokia RTTTL strings (`name:d=4,o=5,b=120:4e5,4p,8c5...`) into Bambu Lab M1006
stepper-motor chime G-code + Web Audio note timeline for live browser & offline Android playback.
"""

from __future__ import annotations

import re
from typing import Any

from .melodies import notes_to_m1006

# RTTTL pitch offsets relative to C in an octave
_NOTE_SEMITONES: dict[str, int] = {
    "c": 0,
    "c#": 1,
    "d": 2,
    "d#": 3,
    "e": 4,
    "f": 5,
    "f#": 6,
    "g": 7,
    "g#": 8,
    "a": 9,
    "a#": 10,
    "b": 11,
    "h": 11,
}

# Built-in starter RTTTL chimes users can load with 1 click and customize
RTTTL_STARTER_PRESETS: list[dict[str, str]] = [
    {
        "id": "finish_chime",
        "name_en": "✨ Clean Workshop Chime",
        "name_pl": "✨ Czysty Gong Warsztatowy",
        "rtttl": "WorkshopChime:d=8,o=5,b=160:c,e,g,4c6",
    },
    {
        "id": "mario_coin",
        "name_en": "🪙 Retro Coin",
        "name_pl": "🪙 Retro Moneta",
        "rtttl": "Coin:d=16,o=5,b=180:b,2e6",
    },
    {
        "id": "level_up",
        "name_en": "🆙 Level Up Fanfare",
        "name_pl": "🆙 Fanfara Level Up",
        "rtttl": "LevelUp:d=16,o=5,b=160:e,g,e6,c6,d6,4g6",
    },
    {
        "id": "zelda_secret",
        "name_en": "🗝️ Secret Chime",
        "name_pl": "🗝️ Sekretny Dzwonek",
        "rtttl": "Secret:d=16,o=5,b=150:g,f#,d#,a4,g#4,e,g#,4c6",
    },
    {
        "id": "nokia_short",
        "name_en": "📱 Classic Ringtone",
        "name_pl": "📱 Klasyczny Dzwonek",
        "rtttl": "Classic:d=8,o=5,b=180:e6,d6,4f#,4g#,c#6,b,4d,4e,b,a,4c#,4e,2a",
    },
    {
        "id": "cyber_alert",
        "name_en": "🚨 Sci-Fi Ready Ping",
        "name_pl": "🚨 Sygnał Sci-Fi Gotowe",
        "rtttl": "SciFi:d=16,o=5,b=140:a,p,a,c6,p,4e6",
    },
]

_TOKEN_RE = re.compile(r"^(\d+)?([a-hp]#?)(\.? )?(\d)?(\.)?$", re.I)


def parse_rtttl_to_m1006(
    rtttl: str,
    volume_pct: int = 80,
    tempo_scale: float = 1.0,
    transpose_semitones: int = 0,
) -> dict[str, Any]:
    """Parse an RTTTL ringtone string into Bambu M1006 G-code and playable note list."""
    raw = str(rtttl or "").strip()
    if not raw:
        raise ValueError("RTTTL string cannot be empty.")
    parts = raw.split(":")
    if len(parts) < 3:
        raise ValueError("Invalid RTTTL format. Expected 'Name:d=4,o=5,b=120:notes...'")

    name = parts[0].strip()[:48] or "Custom Melody"
    defaults_str = parts[1].strip()
    notes_str = ":".join(parts[2:]).strip()

    def_dur = 4
    def_oct = 5
    def_bpm = 120
    for kv in defaults_str.split(","):
        kv = kv.strip().lower()
        if "=" not in kv:
            continue
        k, v = kv.split("=", 1)
        try:
            iv = int(v.strip())
        except ValueError:
            continue
        if k == "d" and iv in (1, 2, 4, 8, 16, 32):
            def_dur = iv
        elif k == "o" and 3 <= iv <= 7:
            def_oct = iv
        elif k == "b" and 30 <= iv <= 400:
            def_bpm = iv

    eff_bpm = max(30.0, min(400.0, def_bpm * max(0.4, min(2.5, float(tempo_scale or 1.0)))))
    vol = max(5, min(100, int(round(volume_pct))))
    trans = max(-24, min(24, int(round(transpose_semitones))))
    whole_ms = (60000.0 / eff_bpm) * 4.0

    # Bambu M1006 note mapping: MIDI note - 12 (A4=69 -> Bambu 57; C5=72 -> 60, etc.)
    tuples: list[tuple[int, int, int]] = []
    preview_notes: list[dict[str, Any]] = []
    raw_tokens = [tok.strip().lower() for tok in notes_str.split(",") if tok.strip()]
    if not raw_tokens:
        raise ValueError("RTTTL contains no notes.")
    if len(raw_tokens) > 120:
        raw_tokens = raw_tokens[:120]

    for tok in raw_tokens:
        # Parse optional duration, pitch (a-g/h/p + optional #), optional dot, optional octave, optional dot
        m = re.match(r"^(\d+)?([a-hp]#?)(\.?)(\d)?(\.?)$", tok)
        if not m:
            continue
        dur_div = int(m.group(1)) if m.group(1) else def_dur
        if dur_div <= 0:
            dur_div = def_dur
        pitch = m.group(2)
        dotted = bool(m.group(3) or m.group(5))
        octv = int(m.group(4)) if m.group(4) else def_oct

        ms = whole_ms / float(dur_div)
        if dotted:
            ms *= 1.5
        dur_10ms = max(2, min(250, int(round(ms / 10.0))))

        if pitch == "p":
            tuples.append((0, dur_10ms, 0))
            preview_notes.append({"note": 0, "freq_hz": 0.0, "dur_ms": dur_10ms * 10, "vol": 0})
            continue

        semi = _NOTE_SEMITONES.get(pitch)
        if semi is None:
            continue
        midi = (octv + 1) * 12 + semi + trans
        # Bambu M1006 A/C/E values = MIDI - 24 (A4=69 -> 45, C5=72 -> 48, E5=76 -> 52)
        midi = max(48, min(96, midi))
        bambu_note = max(24, min(72, midi - 24))
        freq_hz = round(440.0 * (2.0 ** ((midi - 69) / 12.0)), 1)
        tuples.append((bambu_note, dur_10ms, vol))
        preview_notes.append({"note": bambu_note, "freq_hz": freq_hz, "dur_ms": dur_10ms * 10, "vol": vol})

    if not tuples:
        raise ValueError("Could not parse any valid notes from RTTTL.")

    gcode = f"; SpoolPilot Custom Melody: {name}\n" + notes_to_m1006(tuples, volume_pct=100)
    total_ms = sum(n["dur_ms"] for n in preview_notes)
    return {
        "ok": True,
        "name": name,
        "bpm": round(eff_bpm, 1),
        "notes_count": len(tuples),
        "duration_sec": round(total_ms / 1000.0, 2),
        "gcode": gcode,
        "preview_notes": preview_notes,
    }
