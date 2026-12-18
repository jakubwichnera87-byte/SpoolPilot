"""Find a sliced plate for a repeat job. Inferred matches are for forecasts only."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import logging
import re
import time
import zipfile

from ..db import get_data_dir, get_db
from ..threemf import Parsed3MF, parse_3mf_file
from . import print_recovery, studio_plan

logger = logging.getLogger(__name__)


@dataclass
class Candidate:
    source: str
    parsed: Parsed3MF
    digest: str
    created: float


_uploads = OrderedDict()


def fitted(state):
    raw = (state.get("printer_info") or {}).get("stable_nozzle_diameter")
    try:
        return float(str(raw).replace(",", "."))
    except ValueError:
        return None


def compatible(candidate, session, state):
    parsed = candidate.parsed
    nozzle = fitted(state)
    plate = studio_plan.plate_number(state) or session.plate_idx
    hint = session.project_hint
    if hint and hint.matches(state, session):
        if hint.digest and candidate.digest != hint.digest:
            return False
        plate = plate or hint.plate
    return (parsed.total_layers and parsed.total_layers == session.total_layers
            and (not plate or parsed.plate_index == plate)
            and (not nozzle or parsed.nozzle_mm == nozzle))


def _read(path, plate, source):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 250 * 1024**2:
        return
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        if len(items) > 4096 or sum(i.file_size for i in items) > 768 * 1024**2:
            return
        plates = [int(m[1]) for item in items if item.file_size and
                  (m := re.fullmatch(r"Metadata/plate_(\d+)\.gcode", item.filename))]
        if not plates or (plate and plate not in plates) or (not plate and len(plates) != 1):
            return
    parsed = parse_3mf_file(path, plate or plates[0])
    if not parsed.total_layers or not parsed.slots or not 0 < parsed.total_grams <= 10000:
        return
    parsed.thumbnail_bytes = None
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
    return Candidate(source, parsed, digest, time.monotonic())


async def remember(printer, name, path, plate):
    key = printer, studio_plan.title_key(name), plate
    _uploads.pop(key, None)
    if not name.lower().endswith(".3mf"):
        return
    try:
        item = await asyncio.to_thread(_read, path, plate, "cache")
        if item:
            _uploads[key] = item
            while len(_uploads) > 16:
                _uploads.popitem(last=False)
    except Exception:
        logger.debug("Could not cache uploaded plate", exc_info=True)


async def discover(hub, session):
    if session.ams_type != "ams_lite" or session.parsed_3mf or not session.total_layers:
        return
    name = studio_plan.title_key(session.subtask_name)
    if not name or re.fullmatch(r"(plate[ _]?\d+|untitled|wydruk|print job|default)", name):
        return
    plate = studio_plan.plate_number(hub.state) or session.plate_idx
    found = [v for (pid, title, _), v in _uploads.items()
             if pid == session.printer_id and title == name and time.monotonic() - v.created < 86400
             and compatible(v, session, hub.state)]
    if not found:
        conn = await get_db()
        try:
            rows = await (await conn.execute("""
                SELECT id, title, filename, plate_index,
                       CASE WHEN json_valid(resume_file_json) THEN json_extract(resume_file_json,'$.name') END AS job_name
                FROM prints
                WHERE printer_id=? AND status='completed' AND archive_3mf_path IS NOT NULL
                  AND (total_layers=? OR total_layers IS NULL) ORDER BY id DESC LIMIT 200
                """, (session.printer_id, session.total_layers))).fetchall()
        finally:
            await conn.close()
        matches = [r for r in rows if name in (studio_plan.title_key(r["job_name"]), studio_plan.title_key(r["title"]), studio_plan.title_key(r["filename"]))
                   and (not plate or not r["plate_index"] or r["plate_index"] == plate)]
        for row in matches[:4]:
            try:
                path = print_recovery._archive(get_data_dir(), row["id"])
                candidate = await asyncio.to_thread(_read, path, plate or row["plate_index"], "archive")
                if candidate and compatible(candidate, session, hub.state):
                    found.append(candidate)
            except Exception:
                logger.debug("Skipping unreadable archived slice", exc_info=True)
    if not found or session.finalized or hub._active_session is not session or session.parsed_3mf:
        return
    # A title and layer count can recur with different profiles or paint schemes.
    if any(v.parsed.slots != found[0].parsed.slots or v.parsed.nozzle_mm != found[0].parsed.nozzle_mm
           or v.parsed.plate_index != found[0].parsed.plate_index for v in found):
        return
    session.repeat_plate = found[0]
    await hub.broadcast("refresh")
