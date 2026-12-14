"""SpoolPilot Debug Logger — Thread-Safe Sanitized Ring Buffer & Optional Rotating File Log.

Provides:
- Automatic secret redaction (JWTs, Bearer tokens, access codes, passwords, API keys, webhooks)
- In-memory ring buffer (last 600 log entries) available via /api/debug/logs
- Optional rotating file log (SPOOLPILOT_DATA_DIR/logs/spoolpilot_debug.log) toggled live by `debug_logging`
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections import deque
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
_RING: deque[dict[str, Any]] = deque(maxlen=600)
_RING_HANDLER: "_RingBufferHandler | None" = None
_DEBUG_ENABLED = False
_FILE_HANDLER: RotatingFileHandler | None = None
_LOG_FILE_PATH: Path | None = None
_LOG_SEQ = 0

# Patterns for automatic secret redaction so exported diagnostic logs are always safe to share
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{6,}\b")
_BEARER_RE = re.compile(r"(Authorization\s*[:=]\s*Bearer\s+|Bearer\s+)([A-Za-z0-9._\-~+/=]{8,})", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"((?:access_code|bambu_cloud_token|bambu_cloud_refresh_token|pc_pair_token|api_key|thingiverse_api_token|discord_webhook|webhook_url|telegram_bot_token|password|passwd|secret)\s*[\"']?\s*[:=]\s*[\"']?)([^\"'\s,&;}\]]{3,})",
    re.IGNORECASE,
)


def redact_secrets(text: str) -> str:
    """Mask tokens, JWTs, passwords, access codes, and webhooks from any log message."""
    if not text:
        return ""
    out = _JWT_RE.sub("[REDACTED_JWT]", str(text))
    out = _BEARER_RE.sub(r"\1[REDACTED_TOKEN]", out)
    out = _KV_SECRET_RE.sub(r"\1[REDACTED]", out)
    return out


class _RingBufferHandler(logging.Handler):
    """Captures sanitized log records into an in-memory ring buffer."""

    def emit(self, record: logging.LogRecord) -> None:
        global _LOG_SEQ
        try:
            # Skip noisy low-level third-party DEBUG chatter unless debug mode is ON
            if record.levelno < logging.INFO and not _DEBUG_ENABLED:
                return
            msg = self.format(record) if self.formatter else record.getMessage()
            safe_msg = redact_secrets(msg)
            ts = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            with _LOCK:
                _LOG_SEQ += 1
                _RING.append(
                    {
                        "seq": _LOG_SEQ,
                        "ts": ts,
                        "level": record.levelname,
                        "logger": record.name,
                        "message": safe_msg[:2000],
                    }
                )
        except Exception:
            pass


class _SanitizingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


def _resolve_log_path(data_dir: Path | str | None = None) -> Path:
    if data_dir is not None:
        base = Path(data_dir)
    else:
        env_dir = os.environ.get("SPOOLPILOT_DATA_DIR")
        base = Path(env_dir) if env_dir else Path(__file__).resolve().parents[1] / "data"
    log_dir = base / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / "spoolpilot_debug.log"


def _ensure_ring_handler_attached() -> None:
    """Guarantee the ring-buffer handler is attached to root (survives uvicorn / basicConfig(force=True))."""
    global _RING_HANDLER
    root = logging.getLogger()
    if _RING_HANDLER is None:
        _RING_HANDLER = _RingBufferHandler()
        _RING_HANDLER.setLevel(logging.DEBUG)
        _RING_HANDLER.setFormatter(logging.Formatter("%(message)s"))
    if _RING_HANDLER not in root.handlers:
        root.addHandler(_RING_HANDLER)


def install_debug_logging(data_dir: Path | str | None = None, enabled: bool = False) -> Path:
    """Attach the ring-buffer handler and configure debug logging level/file."""
    global _LOG_FILE_PATH
    with _LOCK:
        _LOG_FILE_PATH = _resolve_log_path(data_dir)
        root = logging.getLogger()
        _ensure_ring_handler_attached()
        if root.level == logging.NOTSET or root.level > logging.INFO:
            root.setLevel(logging.INFO)
        set_debug_logging_enabled(enabled, data_dir=data_dir)
        return _LOG_FILE_PATH


def is_debug_logging_enabled() -> bool:
    return bool(_DEBUG_ENABLED)


def get_log_file_path() -> str:
    return str(_LOG_FILE_PATH) if _LOG_FILE_PATH else ""


def set_debug_logging_enabled(enabled: bool, data_dir: Path | str | None = None) -> bool:
    """Enable or disable verbose DEBUG logging & rotating file capture at runtime."""
    global _DEBUG_ENABLED, _FILE_HANDLER, _LOG_FILE_PATH
    flag = bool(enabled)
    with _LOCK:
        _DEBUG_ENABLED = flag
        if data_dir is not None or _LOG_FILE_PATH is None:
            _LOG_FILE_PATH = _resolve_log_path(data_dir)

        root = logging.getLogger()
        _ensure_ring_handler_attached()
        sp_logger = logging.getLogger("spoolpilot")
        backend_logger = logging.getLogger("backend")

        if flag:
            sp_logger.setLevel(logging.DEBUG)
            backend_logger.setLevel(logging.DEBUG)
            if root.level > logging.DEBUG or root.level == logging.NOTSET:
                root.setLevel(logging.DEBUG)
            # Keep noisy httpcore/hpack/urllib3 at INFO even in debug mode
            for noisy in ("httpcore", "httpx", "hpack", "urllib3", "aiosqlite", "PIL", "matplotlib"):
                logging.getLogger(noisy).setLevel(logging.INFO)
            if _FILE_HANDLER is None and _LOG_FILE_PATH is not None:
                try:
                    fh = RotatingFileHandler(
                        str(_LOG_FILE_PATH),
                        maxBytes=2 * 1024 * 1024,
                        backupCount=3,
                        encoding="utf-8",
                    )
                    fh.setLevel(logging.DEBUG)
                    fh.setFormatter(
                        _SanitizingFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
                    )
                    root.addHandler(fh)
                    _FILE_HANDLER = fh
                except OSError:
                    _FILE_HANDLER = None
        else:
            sp_logger.setLevel(logging.INFO)
            backend_logger.setLevel(logging.INFO)
            if root.level < logging.INFO:
                root.setLevel(logging.INFO)
            if _FILE_HANDLER is not None:
                try:
                    root.removeHandler(_FILE_HANDLER)
                    _FILE_HANDLER.close()
                except Exception:
                    pass
                _FILE_HANDLER = None
        return _DEBUG_ENABLED


def record_event(level: str, logger_name: str, message: str) -> None:
    """Record a sanitized diagnostic event directly into the SpoolPilot logger."""
    lvl = getattr(logging, str(level or "INFO").upper(), logging.INFO)
    logging.getLogger(logger_name or "spoolpilot").log(lvl, redact_secrets(message))


def get_recent_logs(limit: int = 250, level: str = "ALL", query: str = "") -> list[dict[str, Any]]:
    """Return newest sanitized log entries matching optional level and substring filter."""
    cap = max(1, min(600, int(limit or 250)))
    want_lvl = str(level or "ALL").strip().upper()
    q = str(query or "").strip().lower()
    with _LOCK:
        items = list(_RING)
    if want_lvl and want_lvl != "ALL":
        if want_lvl in ("WARN", "WARNING"):
            items = [x for x in items if x["level"] in ("WARNING", "WARN", "ERROR", "CRITICAL")]
        elif want_lvl == "ERROR":
            items = [x for x in items if x["level"] in ("ERROR", "CRITICAL")]
        else:
            items = [x for x in items if x["level"] == want_lvl]
    if q:
        items = [
            x
            for x in items
            if q in x["message"].lower() or q in x["logger"].lower() or q in x["level"].lower()
        ]
    return items[-cap:]


def clear_logs() -> None:
    """Clear the in-memory ring buffer and truncate the active debug log file if present."""
    with _LOCK:
        _RING.clear()
        if _LOG_FILE_PATH is not None and _LOG_FILE_PATH.is_file():
            try:
                _LOG_FILE_PATH.write_text("", encoding="utf-8")
            except OSError:
                pass


def export_debug_bundle(meta: dict[str, Any] | None = None, limit: int = 600) -> str:
    """Build a sanitized plain-text diagnostic report ready to download or share."""
    lines = [
        "============================================================",
        "SpoolPilot Diagnostic Debug Log (Sanitized — Secrets Redacted)",
        f"Generated UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}Z",
        f"Debug Mode:    {'ON' if _DEBUG_ENABLED else 'OFF'}",
    ]
    if meta:
        for k, v in meta.items():
            lines.append(f"{k}: {redact_secrets(str(v))}")
    lines.append("============================================================")
    lines.append("")
    for item in get_recent_logs(limit=limit, level="ALL", query=""):
        lines.append(f"{item['ts']}Z [{item['level']:7s}] {item['logger']}: {item['message']}")
    return "\n".join(lines) + "\n"
