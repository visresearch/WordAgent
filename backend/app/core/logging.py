"""
Application logging configuration.

This module keeps logging on the Python standard library so FastAPI,
uvicorn, packaged builds, and future GUI log handlers can share one pipeline.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

DEFAULT_LOG_FORMAT = "[%(asctime)s][%(levelname)s][%(name)s] %(message)s"
DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
ANSI_RESET = "\033[0m"
ANSI_COLORS = {
    logging.DEBUG: "\033[2m",
    logging.WARNING: "\033[33m",
    logging.ERROR: "\033[31m",
    logging.CRITICAL: "\033[1;31m",
}


def _get_default_data_dir() -> Path:
    if sys.platform.startswith("linux"):
        return Path.home() / ".wence_ai" / "wence_data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "WenCe AI" / "wence_data"
    return Path(sys.executable).resolve().parent / "wence_data"


def _get_wence_data_dir() -> Path:
    data_dir = os.environ.get("WENCE_DATA_DIR")
    if data_dir:
        return Path(data_dir)

    if getattr(sys, "frozen", False):
        return _get_default_data_dir()

    if sys.platform.startswith("linux") or sys.platform == "darwin":
        return _get_default_data_dir()

    return Path(__file__).resolve().parents[2] / "wence_data"


def _normalize_log_level(level: str | int | None) -> int:
    if isinstance(level, int):
        return level

    raw = (level or os.environ.get("WORDAGENT_LOG_LEVEL") or os.environ.get("LOG_LEVEL") or "INFO").strip().upper()
    return getattr(logging, raw, logging.INFO)


class ColorFormatter(logging.Formatter):
    """ANSI color formatter for console logs only."""

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        color = ANSI_COLORS.get(record.levelno)
        if not color:
            return message
        return f"{color}{message}{ANSI_RESET}"


class RoutineLogFilter(logging.Filter):
    """Demote routine third-party INFO records before handlers check their levels."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.INFO:
            return True

        args = record.args
        status = None
        routine = False
        if record.name == "uvicorn.access":
            if record.msg == '%s - "%s %s HTTP/%s" %d' and isinstance(args, tuple) and len(args) == 5:
                status = args[4]
        elif record.name == "uvicorn.error":
            routine = record.msg in (
                '%s - "WebSocket %s" [accepted]',
                "connection open",
                "connection closed",
            )
        elif record.name in ("httpx", "httpx2"):
            if record.msg == 'HTTP Request: %s %s "%s %d %s"' and isinstance(args, tuple) and len(args) == 5:
                status = args[3]
        elif record.name == "mcp.server.lowlevel.server":
            routine = record.msg == "Processing request of type %s"
        elif record.name == "mcp.server.streamable_http_manager":
            routine = record.msg in (
                "StreamableHTTP session manager started",
                "StreamableHTTP session manager shutting down",
            )

        # Keep failed HTTP requests and unknown record formats visible at INFO.
        if routine or (isinstance(status, int) and 200 <= status < 400):
            record.levelno = logging.DEBUG
            record.levelname = logging.getLevelName(logging.DEBUG)
        return True


_routine_log_filter = RoutineLogFilter()


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from text."""

    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)


def _enable_windows_ansi() -> None:
    if os.name != "nt":
        return
    try:
        import colorama

        colorama.just_fix_windows_console()
    except Exception:
        pass


def _get_log_file() -> Path:
    return get_log_dir() / f"{datetime.now():%Y-%m-%d}.log"


def get_log_dir() -> Path:
    """Return the directory where application log files are stored."""

    return _get_wence_data_dir() / "logs"


def configure_logging(
    *,
    level: str | int | None = None,
    log_file: str | Path | None = None,
    enable_file: bool = True,
    force: bool = False,
) -> None:
    """Configure root, application, and uvicorn loggers.

    The function is intentionally idempotent. Use ``force=True`` only when the
    caller needs to rebuild handlers after replacing stdout/stderr.
    """

    root = logging.getLogger()
    if getattr(root, "_wence_logging_configured", False) and not force:
        return

    log_level = _normalize_log_level(level)
    formatter = logging.Formatter(DEFAULT_LOG_FORMAT, datefmt=DEFAULT_DATE_FORMAT)

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(log_level)
    _enable_windows_ansi()
    stream_handler.setFormatter(ColorFormatter(DEFAULT_LOG_FORMAT, datefmt=DEFAULT_DATE_FORMAT))
    root.addHandler(stream_handler)

    if enable_file:
        target = Path(log_file) if log_file else _get_log_file()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                target,
                maxBytes=5 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setLevel(log_level)
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError as exc:
            root.warning("Log file initialization failed: %s", exc)

    root.setLevel(log_level)
    logging.captureWarnings(True)

    # Keep the shared configuration intact with log_config=None and
    # log_level=None in uvicorn.run. Demote routine records rather than
    # disabling access logging, so DEBUG can still show successful requests.
    for logger_name in (
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "httpx",
        "httpx2",
        "mcp.server.lowlevel.server",
        "mcp.server.streamable_http_manager",
    ):
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(log_level)
        logger.addFilter(_routine_log_filter)

    for logger_name in (
        "sqlalchemy",
        "sqlalchemy.engine",
        "sqlalchemy.pool",
        "httpcore",
        "httpcore2",
        "mcp.client.streamable_http",
    ):
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(logging.WARNING)

    logging.getLogger("wence").setLevel(log_level)
    setattr(root, "_wence_logging_configured", True)


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a project logger."""

    if not name:
        return logging.getLogger("wence")
    if name.startswith("wence"):
        return logging.getLogger(name)
    return logging.getLogger(f"wence.{name}")
