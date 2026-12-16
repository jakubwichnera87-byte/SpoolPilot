"""Distribute one slicer filament's booked weight across physical reels."""
from __future__ import annotations

import math
from typing import Any, Callable

Tray = tuple[int, int]


def feeding_weights(
    owner: Tray,
    feed: list[tuple[int, Tray]],
    snapshot: dict[Tray, int],
    changes: list[tuple[int, Tray, int]],
    stop_layer: int,
    share: Callable[[int, int], float],
) -> dict[tuple[Tray, int | None], float]:
    """Combine tray switches and reassignments. Each layer belongs to one reel.

    Changes on layer L take effect before L. A spool can be reloaded while its
    tray is inactive. A repeated report, or a switch after cancellation, must
    not take weight from a different segment.
    """
    if len({tray for _, tray in feed}) < 2:
        feed = [(0, owner)]
    trays = {tray for _, tray in feed}
    # A layer counter can briefly move backwards. Follow event order for the
    # feed, never re-open the part of the print we have already distributed.
    switches: dict[int, Tray] = {}
    boundary = -1
    for i, (layer, tray) in enumerate(feed):
        boundary = -1 if i == 0 else max(boundary, 0, layer - 1)
        if boundary >= stop_layer:
            break
        switches[boundary] = tray
    updates: dict[int, dict[Tray, int]] = {}
    for layer, tray, sid in changes:
        if tray in trays and 0 <= layer <= stop_layer:
            updates.setdefault(max(0, layer - 1), {})[tray] = sid
    if len(switches) < 2 and not updates and switches.get(-1) == owner:
        return {}

    active = owner
    assigned = dict(snapshot)
    spans: dict[tuple[Tray, int | None], float] = {}
    boundaries = sorted(set(switches) | set(updates) | {stop_layer})
    for start, end in zip(boundaries, boundaries[1:]):
        assigned.update(updates.get(start, {}))
        active = switches.get(start, active)
        key = (active, assigned.get(active))
        weight = share(start, end)
        if weight > 0:
            spans[key] = spans.get(key, 0.0) + weight
    return spans


def _allocate(units: int, weights: list[float]) -> list[int]:
    """Largest remainders preserve integral hundredths, including signed deltas."""
    total = sum(weights)
    if not weights:
        return []
    if total <= 0:
        return [units] + [0] * (len(weights) - 1)
    exact = [abs(units) * (w / total) for w in weights]
    whole = [math.floor(x) for x in exact]
    order = sorted(range(len(whole)), key=lambda i: exact[i] - whole[i], reverse=True)
    for i in order[:abs(units) - sum(whole)]:
        whole[i] += 1
    return [-n for n in whole] if units < 0 else whole


def allocate_reels(grams: float, details: dict[str, Any] | None, weights: list[float]) -> list[tuple[float, dict[str, Any]]]:
    """Keep the original filament totals, charging startup only to the first reel.

    Repeating the entire breakdown on each reel inflates the repair preview and
    makes the per-spool diagnostics disagree with actual stock deductions.
    """
    if not weights:
        return []
    source = details or {}
    copies = [dict(source) for _ in weights]
    total = round(grams * 100)
    start = min(total, max(0, round(float(source.get("startup_overhead_g") or source.get("overhead_g") or 0) * 100)))
    parts = _allocate(total - start, weights)
    parts[0] += start
    charged = [weight if units else 0 for weight, units in zip(weights, parts)]
    for key, alias in (
        ("base_slicer_g", "raw_g"), ("density_delta_g", None),
        ("waste_factor_g", None), ("ams_waste_g", "ams_swap_waste_g"),
    ):
        value = source.get(key, source.get(alias) if alias else None)
        if value is None:
            continue
        values = _allocate(round(float(value) * 100), charged)
        for row, units in zip(copies, values):
            row[key] = units / 100
            if alias:
                row[alias] = row[key]
    swaps = _allocate(int(source.get("ams_swaps") or 0), charged)
    for index, row in enumerate(copies):
        row["total_deducted_g"] = parts[index] / 100
        row["startup_overhead_g"] = row["overhead_g"] = start / 100 if index == 0 else 0.0
        row["ams_swaps"] = swaps[index]
        if index:
            row["overhead_source"] = "none"
            row["flow_cali_active"] = False
        if len(copies) > 1:
            # The stop-layer bound describes the whole tool, not each new reel.
            row.pop("base_before_stop_layer_g", None)
            row.pop("stopped_layer", None)
    return [(g / 100, row) for g, row in zip(parts, copies)]
