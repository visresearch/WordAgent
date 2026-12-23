"""Per-chat tool call capture for persisted conversation history."""

from __future__ import annotations

import contextvars
from typing import Any

from app.services.utils.serialization import to_jsonable

_current_tool_log: contextvars.ContextVar[list[dict] | None] = contextvars.ContextVar("_current_tool_log", default=None)


def set_current_tool_log(log: list[dict] | None):
    """Bind the current worker thread to a mutable tool log list."""
    _current_tool_log.set(log)


def append_tool_call(
    *,
    tool: str,
    input: Any = None,
    output: Any = None,
    error: bool = False,
    agent: str | None = None,
    repaired: bool = False,
    is_mcp: bool | None = None,
) -> None:
    """Append one tool invocation to the active per-chat log."""
    log = _current_tool_log.get()
    if log is None:
        return

    item = {
        "tool": tool,
        "input": to_jsonable(input, expand=True),
        "output": to_jsonable(output, expand=True),
        "error": bool(error),
    }
    if agent:
        item["agent"] = agent
    if repaired:
        item["repaired"] = True
    if is_mcp is not None:
        item["is_mcp"] = bool(is_mcp)
    log.append(item)


def build_tool_json(log: list[dict]) -> dict:
    """Return the persisted tool_json payload."""
    return {"calls": to_jsonable(log, expand=True)}
