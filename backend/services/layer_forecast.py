"""Small, read-only usage curves for an Android phone leaving a PC or Pi server."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from ..gcode_analysis import apply_filament_loss_factor

# Bound the mobile snapshot and CPU work on a Raspberry Pi 3B. Typically one
# point per layer for single-material jobs. Empty layers cost nothing.
MAX_POINTS = 4096


@dataclass(frozen=True)
class LayerTool:
    bay: int
    tool: int
    grams: float
    waste: float
    start: float
    density: float
    swap: float


def _build(ga, session, factors, tools):
    if len(ga.mm_layer_tool) > MAX_POINTS + 1 or len(tools) > 64:
        return {}
    if sum(len(row) for row in ga.mm_layer_tool.values()) > MAX_POINTS + len(tools):
        return {}
    selected = {t.tool: t for t in tools}
    if not selected or len(selected) != len(tools):
        return {}
    events = defaultdict(Counter)
    for layer, tool in factors.swap_events():
        if tool in selected:
            events[layer][tool] += 1
    lengths = {t: ga.tool_total_mm(t) for t in selected}
    if min(lengths.values()) <= 0:
        return {}
    used_mm, swaps, previous, by_bay = Counter(), Counter(), Counter(), Counter()
    curves = defaultdict(list)

    def cost(t, mm):
        if mm <= 0:
            return 0
        raw = round(t.grams * min(1., mm / lengths[t.tool]), 2)
        return round(100 * apply_filament_loss_factor(
            raw, t.waste, t.start, density_ratio=t.density,
            ams_changes_count=swaps[t.tool], ams_change_waste_g=t.swap))

    layers = sorted(ga.mm_layer_tool.keys() | events.keys())
    if not layers or layers[0] < 0 or layers[-1] > session.total_layers or len(layers) > MAX_POINTS + 1:
        return {}
    first = next((layer for layer in layers if layer > 0), None)
    for layer in layers:
        swaps.update(events.get(layer, {}))
        if layer == 0:
            for tool in selected:
                used_mm[tool] = ga.counted_mm_in_layer(tool, 0, session.skipped_objects)
            continue
        middle, end = Counter(), Counter()
        changed = ga.mm_layer_tool.get(layer, {}).keys() | events.get(layer, {}).keys()
        if layer == first:
            changed.update(selected)
        for tool in changed & selected.keys():
            t = selected[tool]
            step = ga.counted_mm_in_layer(tool, layer, session.skipped_objects)
            mid = cost(t, used_mm[tool] + .5 * step)
            used_mm[tool] += step
            done = cost(t, used_mm[tool])
            if done != previous[tool] or mid != done:
                middle[t.bay] += mid - previous[tool]
                end[t.bay] += done - previous[tool]
                previous[tool] = done
        for bay in end:
            # Hundredths of a gram at the midpoint and end. A gap means
            # this feed is idle, so the phone keeps the previous end value.
            curves[bay].append([layer, by_bay[bay] + middle[bay], by_bay[bay] + end[bay]])
            by_bay[bay] += end[bay]
    return dict(curves) if sum(map(len, curves.values())) <= MAX_POINTS else {}


def attach_layers(session, factors, tools, rows):
    """Reuse the immutable G-code analysis until a plan input changes."""
    ga = session.gcode
    if not ga or not tools or not session.total_layers or session.mid_print_swaps:
        return
    if ga.total_layers and ga.total_layers != session.total_layers:
        return
    revision = (session.total_layers, tuple(session.ams_mapping or ()),
                tuple(sorted(session.skipped_objects.items())), tuple(tools))
    cache = session.layer_forecast_cache
    if cache is None or cache[0] is not ga or cache[1] != revision:
        cache = (ga, revision, _build(ga, session, factors, tools))
        session.layer_forecast_cache = cache
    for row in rows:
        points = cache[2].get(row["slot_id"])
        if (row["source"] == "3mf" and row["planned_g"] and points
                and points[-1][2] == round(row["planned_g"] * 100)):
            row["layer_usage"] = points
