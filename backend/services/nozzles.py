"""Nozzle identity belongs to a print. Never infer old jobs from today's hotend."""
from __future__ import annotations

SIZES = (.2, .4, .6, .8)


def diameter(value):
    try:
        mm = float(str(value).strip().replace(",", "."))
    except (ValueError, TypeError):
        return None
    return mm if mm in SIZES else None


def agreed(*values):
    sizes = {diameter(v) for v in values if v not in (None, "")}
    return next(iter(sizes)) if len(sizes) == 1 else None


def job_nozzle(session, plate=None):
    ga = getattr(session, "gcode", None)
    raw = (getattr(ga, "settings", None) or {}).get("nozzle_diameter")
    return agreed(getattr(plate, "nozzle_mm", None), raw,
                  *(getattr(session, "observed_nozzles", None) or ()))
