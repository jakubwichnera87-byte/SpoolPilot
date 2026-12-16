"""Keep a Studio preview, layer inspection and LAN start on the same numbered plate."""
from __future__ import annotations

import math
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile


def sliced_plates(archive: ZipFile) -> dict[int, str]:
    entries: dict[int, str] = {}
    for name in archive.namelist():
        match = re.fullmatch(r"Metadata/plate_([1-9]\d*)\.gcode", name)
        if match:
            number = int(match[1])
            if number in entries:
                raise ValueError(f"Duplicated plate {number}")
            if archive.getinfo(name).file_size:
                entries[number] = name
    return dict(sorted(entries.items()))


def plate_numbers(path: Path) -> list[int]:
    if path.suffix.lower() != ".3mf":
        return []
    with ZipFile(path) as archive:
        return list(sliced_plates(archive))


def selected_plate(numbers: dict[int, str], requested: int | None) -> int | None:
    if requested is not None and requested not in numbers:
        raise ValueError(f"Missing sliced plate {requested}")
    return requested if requested is not None else next(iter(numbers), None)


def sliced_summary(raw: bytes, number: int | None) -> tuple[float, int]:
    """Prefer a single plate's total. Flush is already included in used_g."""
    try:
        plates = ElementTree.fromstring(raw).findall(".//plate")
    except ElementTree.ParseError:
        return 0, 0
    for plate in plates:
        meta = {m.get("key"): m.get("value") for m in plate.findall("metadata")}
        if number is not None and meta.get("index") != str(number):
            if len(plates) != 1 or meta.get("index") is not None:
                continue
        if number is None and len(plates) != 1:
            return 0, 0

        def positive(text: str | None) -> float:
            try:
                value = float(text or 0)
                return value if math.isfinite(value) and value > 0 else 0
            except ValueError:
                return 0

        used = positive(meta.get("weight")) or sum(positive(f.get("used_g")) for f in plate.findall("filament"))
        return round(used, 2), int(positive(meta.get("prediction")))
    return 0, 0
