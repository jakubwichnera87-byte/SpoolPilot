"""Generate the shared offline catalog from built-in constants only (PYTHONPATH=. python scripts/export_builtin_catalog.py)."""
import json
from pathlib import Path

from backend.db import DEFAULT_SPOOL_TARES
from backend.filament_catalog import get_full_builtin_color_catalog

TARGET = Path(__file__).resolve().parents[1] / "ui/src/standalone/builtinCatalog.json"


def catalog():
    return {
        "colors": [
            dict(manufacturer=m, material=f, color_name=n, hex_color=h)
            for m, f, n, h in sorted(get_full_builtin_color_catalog())
        ],
        "tares": [dict(name=n, core_weight=w) for n, w in sorted(DEFAULT_SPOOL_TARES)],
    }


if __name__ == "__main__":
    TARGET.write_text(json.dumps(catalog(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
