"""SpoolPilot G-code & Profile Studio package (integrated Bambu G-code Preset Engine)."""

from __future__ import annotations

from .engine import (
    FILAMENT_PRESET_SPECS,
    MELODIES,
    MELODY_PRESET_MAP,
    PRESET_BY_ID,
    PRESETS,
    PROCESS_PRESET_SPECS,
    Preset,
)
from .melodies import MELODY_SPECS, notes_to_m1006, scale_m1006_volume
from .wizard_engine import WIZARD_MELODY_OPTIONS, WizardConfig

__all__ = [
    "FILAMENT_PRESET_SPECS",
    "MELODIES",
    "MELODY_PRESET_MAP",
    "MELODY_SPECS",
    "PRESETS",
    "PRESET_BY_ID",
    "PROCESS_PRESET_SPECS",
    "Preset",
    "WIZARD_MELODY_OPTIONS",
    "WizardConfig",
    "notes_to_m1006",
    "scale_m1006_volume",
]
