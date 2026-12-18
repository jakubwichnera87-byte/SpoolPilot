"""Preserve the selected plate across process restarts without relying on a mutable printer cache."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


def _stable(value):
    text = str(value or "").strip()
    return text if text not in ("", "0", "-1") else ""


def same_job(saved_task, saved_subtask, task, subtask) -> bool | None:
    """True for a match, False for a conflict, None when IDs cannot be compared."""
    matched = None
    for previous, current in ((saved_task, task), (saved_subtask, subtask)):
        previous, current = _stable(previous), _stable(current)
        if previous and current:
            if previous != current:
                return False
            matched = True
    return matched


def _archive(root: Path, job_id: int):
    folder = root / "archives"
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise ValueError("Invalid archive directory")
    path = folder / f"print_{int(job_id)}.gcode.3mf"
    if path.is_symlink():
        raise ValueError("Invalid print file")
    return path


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def preserve(root, session, path, parsed):
    """An atomic rename on the data volume leaves one archive, even after a crash."""
    try:
        if not session.printer_id or not session.print_db_id or session.finalized:
            return path, None
        if path.is_symlink() or path.resolve().parent != (root / "temp").resolve():
            return path, None
        dest = _archive(root, session.print_db_id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        receipt = json.dumps(dict(job=session.print_db_id, printer=session.printer_id,
            subtask=_stable(session.subtask_id), task=_stable(session.task_id),
            plate=parsed.plate_index, layers=parsed.total_layers, name=getattr(session, "subtask_name", ""), sha256=_digest(path)))
        os.replace(path, dest)
        return dest, receipt
    except (OSError, ValueError, TypeError):
        logger.warning("Could not preserve current print file for restart")
        return path, None


def recover(root, session, wanted_plate):
    """Never use a path from a backup, a title alone, or another device's file."""
    try:
        data=json.loads(session.resume_file_json)
        if not isinstance(data,dict) or data.get("job")!=session.print_db_id or data.get("printer")!=session.printer_id:
            return None
        if not session.print_db_id or not session.printer_id:
            return None
        if same_job(data.get("task"), data.get("subtask"), session.task_id, session.subtask_id) is not True:
            return None
        if wanted_plate and wanted_plate != data.get("plate"):
            return None
        if session.total_layers and data.get("layers") and session.total_layers!=data["layers"]:
            return None
        path=_archive(root,session.print_db_id)
        if path.is_file() and _digest(path)==data["sha256"]:
            return path,data.get("plate")
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        pass
    return None
