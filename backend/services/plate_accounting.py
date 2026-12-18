"""Translate one-based project filament IDs into zero-based G-code tools for V2."""
from __future__ import annotations

from ..gcode_analysis import GcodeAnalysis, default_density_for_material
from ..threemf import Parsed3MF


class PlateAccounting:
    def __init__(self, plate: Parsed3MF, ga: GcodeAnalysis | None, *, session=None, stop_layer=None):
        self.ga = ga
        self.plate = plate
        self.stop_layer = stop_layer
        self.slots = {int(s.slot_id): s for s in plate.slots if s.used_g > 0}
        self.single_t0 = bool(ga and len(plate.slots) == 1 and ga.tools() == [0])
        start = getattr(ga, "start_tool", None)
        self.start_sid = next((sid for sid in self.slots if self.tool(sid) == start), next(iter(self.slots), None))
        mapping = getattr(session, "ams_mapping", None) or []
        self.feeds = {}
        if mapping:
            from ..printer_hub import decode_tray_index
            for sid in self.slots:
                if 0 < sid <= len(mapping):
                    tray = decode_tray_index(mapping[sid - 1])
                    if tray is not None:
                        self.feeds[self.tool(sid)] = tray
        self.changes = self.swaps_until(stop_layer) if ga else self._observed_swaps(session)

    def swap_events(self, layer=None):
        """Several project colours can be printed from a single physical reel."""
        previous = self.feeds.get(self.ga.start_tool)
        for change in self.ga.color_changes_up_to(layer):
            tool = int(change.get("tool", 0))
            tray = self.feeds.get(tool)
            if tray is None or tray != previous:
                yield int(change.get("layer") or 0), tool
            previous = tray

    def swaps_until(self, layer=None):
        counts = {}
        for _, tool in self.swap_events(layer):
            counts[tool] = counts.get(tool, 0) + 1
        return counts

    def _observed_swaps(self, session):
        swaps = int(getattr(session, "live_ams_swaps", 0) or 0)
        if not swaps or len(self.slots) < 2:
            return {}
        counts = {}
        for layer, destination in (getattr(session, "tray_log", None) or [])[1:]:
            if layer < 1:
                continue
            tool = next((t for t, tray in self.feeds.items() if tray == destination), None)
            if tool is not None:
                counts[tool] = counts.get(tool, 0) + 1
        # Older snapshots can lack a tray timeline. Keep the known event total.
        remaining = max(0, swaps - sum(counts.values()))
        count, extra = divmod(remaining, len(self.slots))
        for index, sid in enumerate(self.slots):
            tool = self.tool(sid)
            counts[tool] = counts.get(tool, 0) + count + int(index < extra)
        return counts

    def tool(self, sid: int) -> int:
        return 0 if self.single_t0 else max(0, sid - 1)

    def density(self, sid: int):
        project = (getattr(self.plate, "slot_density", None) or {}).get(sid)
        if self.ga:
            return self.ga.resolve_slicer_density(self.tool(sid), fallback_slot_density=project)
        if project is not None and .6 <= float(project) <= 3:
            return float(project), "3mf_project_settings"
        return None, "unavailable"

    def startup_density(self) -> float:
        if self.start_sid is None:
            return default_density_for_material("PLA")
        density, _ = self.density(self.start_sid)
        return density or default_density_for_material(self.slots[self.start_sid].filament_type or "PLA")

    def includes_flush(self, sid: int) -> bool:
        return bool(float(getattr(self.plate, "purge_grams", 0) or 0) > .05 or
                    (self.ga and self.ga.waste_mm(self.tool(sid), self.stop_layer) > .5))
