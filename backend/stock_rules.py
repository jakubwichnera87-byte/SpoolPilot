"""Shared validation for per-material purchasing thresholds, expressed in grams."""
from __future__ import annotations

import json


def material_reserves(value: object) -> dict[str, int]:
    if not isinstance(value, dict) or len(value) > 128:
        raise ValueError("Expected up to 128 material thresholds.")
    cleaned: dict[str, int] = {}
    for key, threshold in value.items():
        name = key.strip().upper() if isinstance(key, str) else ""
        if not name or len(name) > 60 or not name.isprintable() or name in cleaned:
            raise ValueError("Expected distinct material names.")
        if type(threshold) not in (int, float) or not 0 <= threshold <= 50000 or threshold != int(threshold):
            raise ValueError("Material thresholds must be whole grams between 0 and 50000.")
        cleaned[name] = int(threshold)
    return cleaned


def stored_reserves(settings: dict) -> dict[str, int]:
    try:
        return material_reserves(json.loads(settings.get("material_reserves_g") or "{}"))
    except (ValueError, TypeError, RecursionError):
        return {}
