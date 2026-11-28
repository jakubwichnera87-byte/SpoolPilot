"""Standalone entry point for BambuSpool background web server."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

import uvicorn

from backend.db import LOGS_DIR, ensure_dirs


def configure_logging() -> None:
    ensure_dirs()
    log_file = LOGS_DIR / "bambuspool.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    file_handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(file_handler)

    # Also log to console if attached to a terminal (python.exe vs pythonw.exe)
    if os.sys.stdout is not None and hasattr(os.sys.stdout, "write"):
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        root.addHandler(stream_handler)


def main() -> None:
    configure_logging()
    host = os.environ.get("SPOOLPILOT_HOST") or os.environ.get("BAMBUSPOOL_HOST") or "0.0.0.0"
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
