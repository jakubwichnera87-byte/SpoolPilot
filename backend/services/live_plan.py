"""Read-only material estimates scoped to the current printer and task."""
from dataclasses import dataclass
import math

from ..bambu_cloud import _aggregate_cloud_trays, material_conflict


@dataclass(frozen=True)
class LivePlan:
    device: str
    task: str
    total: float
    trays: dict

    def matches(self, state, session):
        return (self.device == str(state.get("serial_number") or "").strip().upper()
                and self.task in task_ids(state, session)
                and session.printer_id == state.get("printer_id") and not session.finalized)

    def portion(self, pair, polymer, single):
        if not self.trays:
            return self.total if single else 0.0
        row = self.trays.get(pair)
        if not row or row.get("conflict") or material_conflict(row["filament_type"], polymer):
            return 0.0
        return row["raw_grams"]


def task_ids(state, session):
    ids = set()
    for name in ("subtask_id", "task_id"):
        actual = str(state.get(name) or "").strip()
        tracked = str(getattr(session, name, "") or "").strip()
        if actual and tracked and actual != "0" and tracked != "0" and actual != tracked:
            return set()
        if actual == tracked and actual.isdigit() and actual.strip("0"):
            ids.add(actual)
    return ids


def read_plan(state, session, tasks):
    if not session or session.finalized:
        return None
    device = str(state.get("serial_number") or "").strip().upper()
    ids = task_ids(state, session)
    if not device or not ids:
        return None
    found = [t for t in tasks if isinstance(t, dict) and str(t.get("id")) in ids
             and str(t.get("deviceId") or "").strip().upper() == device]
    if len(found) != 1 or str(found[0].get("status")) != "1":
        return None
    job = found[0]
    parts = job.get("amsDetailMapping") or []
    if not isinstance(parts, list) or not all(isinstance(item, dict) for item in parts):
        return None
    try:
        if any(not math.isfinite(float(i.get("weight") or 0)) or float(i.get("weight") or 0) < 0 for i in parts):
            return None
        trays = _aggregate_cloud_trays(parts)
        mapped = sum(row["raw_grams"] for row in trays.values())
        total = float(job.get("weight") or mapped)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None
    if not math.isfinite(total) or total <= 0 or (mapped and abs(mapped-total) > 0.05):
        return None
    plan = LivePlan(device, str(job["id"]), total, trays)
    return plan if plan.matches(state, session) else None
