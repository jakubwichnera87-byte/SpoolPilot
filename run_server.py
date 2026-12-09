"""Standalone entry point for BambuSpool background web server."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

import backend.db as _db_mod
from backend.db import ensure_dirs, get_data_dir


def get_logs_dir() -> Path:
    fn = getattr(_db_mod, "get_logs_dir", None)
    if callable(fn):
        return Path(fn())
    return get_data_dir() / "logs"


def configure_logging() -> None:
    ensure_dirs()
    logs_dir = get_logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "bambuspool.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    file_handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(file_handler)

    # Also log to console if attached to a terminal (python.exe vs pythonw.exe)
    if sys.stdout is not None and hasattr(sys.stdout, "write"):
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        root.addHandler(stream_handler)


def main() -> None:
    configure_logging()
    host = (os.environ.get("SPOOLPILOT_HOST") or os.environ.get("BAMBUSPOOL_HOST") or "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.environ.get("SPOOLPILOT_PORT") or os.environ.get("BAMBUSPOOL_PORT") or "8090")
    logging.getLogger(__name__).info("Starting SpoolPilot on http://%s:%d ...", host, port)
    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
