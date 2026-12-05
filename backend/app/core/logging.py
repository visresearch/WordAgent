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
from contextlib import suppress
from copy import copy
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

DEFAULT_LOG_FORMAT = "[%(asctime)s][%(levelname)s][%(source)s] %(message)s"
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


_AGENT_LOGGERS = (
    "agent",
    "app.services.agent",
    "app.services.middleware",
    "app.services.tools",
    "app.services.memory",
    "app.services.llm_client",
    "app.services.utils",
    "app.services.human_input",
    "app.services.document",
    "app.services.token_usage",
    "app.api.routes.chat",
    "langchain",
    "langchain_core",
    "langchain_openai",
    "langchain_anthropic",
    "langchain_experimental",
    "langchain_mcp_adapters",
    "langgraph",
    "openai",
    "anthropic",
    "mcp.client",
)

_SYSTEM_MESSAGES = {
    "Waiting for application startup.": "正在初始化应用",
    "Application startup complete.": "应用初始化完成",
    "Application startup failed. Exiting.": "应用初始化失败，正在退出",
    "Waiting for application shutdown.": "正在等待应用关闭",
    "Application shutdown complete.": "应用关闭完成",
    "Application shutdown failed. Exiting.": "应用关闭失败，正在退出",
    "Shutting down": "正在关闭 API 服务",
    "Waiting for connections to close. (CTRL+C to force quit)": "正在等待连接关闭（Ctrl+C 强制退出）",
    "Waiting for background tasks to complete. (CTRL+C to force quit)": "正在等待后台任务完成（Ctrl+C 强制退出）",
    "connection open": "WebSocket 连接已建立",
    "connection closed": "WebSocket 连接已关闭",
    "Exception in ASGI application": "ASGI 应用异常",
    "StreamableHTTP session manager started": "MCP HTTP 会话管理器已启动",
    "StreamableHTTP session manager shutting down": "MCP HTTP 会话管理器正在关闭",
}

_PROJECT_PREFIXES = {
    "[Agent]": "",
    "[Agent Error]": "智能体执行失败：",
    "[LangSmith]": "",
    "[SubAgent]": "子智能体：",
    "[LLM]": "模型：",
    "[Memory]": "长期记忆：",
    "[Watchdog]": "空闲监控：",
    "[WebSocket]": "聊天连接：",
    "[WebSocket Stream]": "聊天流：",
    "[ToolCallback]": "工具回调：",
    "[DocumentTool]": "文档工具：",
    "[InvalidToolCall]": "工具参数校验：",
    "[ToolHistory]": "工具历史：",
    "[MCP]": "MCP 工具：",
}


def _log_source(name: str) -> str:
    name = name.removeprefix("wence.").lower()
    if name == "langsmith" or name.startswith("langsmith."):
        return "LangSmith"
    if any(name == prefix or name.startswith(prefix + ".") for prefix in _AGENT_LOGGERS):
        return "Agent"
    return "System"


def _display_message(record: logging.LogRecord) -> str:
    """Localize known library messages while retaining their diagnostic values."""
    message = record.getMessage()
    args = record.args
    if (
        record.name == "uvicorn.access"
        and record.msg == '%s - "%s %s HTTP/%s" %d'
        and isinstance(args, tuple)
        and len(args) == 5
    ):
        client, method, path, version, status = args
        return f"HTTP 访问：{method} {path}（状态码 {status}，客户端 {client}，HTTP/{version}）"
    if (
        record.name in ("httpx", "httpx2")
        and record.msg == 'HTTP Request: %s %s "%s %d %s"'
        and isinstance(args, tuple)
        and len(args) == 5
    ):
        method, url, version, status, reason = args
        return f"HTTP 请求：{method} {url}（状态码 {status}，{version} {reason}）"
    if record.name.startswith(("uvicorn", "mcp.server")):
        if message.strip() in _SYSTEM_MESSAGES:
            return _SYSTEM_MESSAGES[message.strip()]
        if message.startswith("Uvicorn running on "):
            address = message.removeprefix("Uvicorn running on ").removesuffix(" (Press CTRL+C to quit)")
            return f"API 服务已启动，访问地址：{address}"
        process = re.fullmatch(r"(Started|Finished) server process \[(\d+)\]", message)
        if process:
            action = "已启动" if process[1] == "Started" else "已退出"
            return f"服务进程{action}（进程号 {process[2]}）"
        websocket = re.fullmatch(r'(.+) - "WebSocket (.+)" (\[accepted\]|\d+)', message)
        if websocket:
            status = "已接受" if websocket[3] == "[accepted]" else f"状态码 {websocket[3]}"
            return f"WebSocket 连接：{websocket[2]}（{status}，客户端 {websocket[1]}）"
        if message.startswith("Processing request of type "):
            return "正在处理 MCP 请求：" + message.removeprefix("Processing request of type ")
    if record.name.startswith("wence."):
        for prefix, label in _PROJECT_PREFIXES.items():
            if message.startswith(prefix):
                return label + message[len(prefix) :].lstrip()
    return message


class ProjectFormatter(logging.Formatter):
    """Show user-facing sources without changing the underlying logger names."""

    def format(self, record: logging.LogRecord) -> str:
        display = copy(record)
        display.source = _log_source(record.name)
        display.msg = _display_message(record)
        display.args = ()
        return super().format(display)


class ColorFormatter(ProjectFormatter):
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
                "Started server process [%d]",
                "Finished server process [%d]",
                "Waiting for application startup.",
                "Application startup complete.",
                "Waiting for application shutdown.",
            ) or record.getMessage().startswith("Uvicorn running on ")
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
    formatter = ProjectFormatter(DEFAULT_LOG_FORMAT, datefmt=DEFAULT_DATE_FORMAT)

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")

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
            root.warning("日志文件初始化失败：%s", exc)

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
        "langsmith",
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
    root._wence_logging_configured = True


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a project logger."""

    if not name:
        return logging.getLogger("wence")
    if name.startswith("wence"):
        return logging.getLogger(name)
    return logging.getLogger(f"wence.{name}")
