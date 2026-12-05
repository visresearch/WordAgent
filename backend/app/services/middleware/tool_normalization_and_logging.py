"""Normalize document calls and record their final results."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from app.core.logging import get_logger
from app.services.tools.tool_log import append_tool_call
from app.services.utils import normalize_tool_args

logger = get_logger(__name__)

_TOOL_LABELS = {
    "adjust_document": "调整文档格式",
    "read_section_layout": "读取页面布局",
    "set_section_layout": "设置页面布局",
    "ask_user": "向用户提问",
    "copy_document": "复制文档",
    "create_document": "创建文档",
    "delete_document": "删除文档内容",
    "edit_document": "编辑文档",
    "edit_file": "编辑文件",
    "generate_document": "生成文档内容",
    "insert_break": "插入分隔符",
    "list_file": "列出文件",
    "load_skill_context": "加载技能",
    "python_repl": "执行 Python 代码",
    "read_document": "读取文档",
    "list_document": "列出打开的文档",
    "read_file": "读取文件",
    "run_sub_agent": "运行子智能体",
    "search_document": "搜索文档",
    "summary_document": "获取文档摘要",
    "view_document": "查看文档",
    "write_todos": "更新任务列表",
}
_BUILTIN_TOOL_NAMES = set(_TOOL_LABELS)


def _tool_label(name: str) -> str:
    label = _TOOL_LABELS.get(name)
    return f"{label}（{name}）" if label else f"MCP 工具 {name}"


def _is_mcp_tool(tool_name: str) -> bool:
    return tool_name.startswith("mcp_") or tool_name not in _BUILTIN_TOOL_NAMES


def _normalized_request(request: ToolCallRequest) -> ToolCallRequest:
    """Apply WordAgent's argument normalization before every tool attempt."""
    tool_call = request.tool_call
    normalized_args = normalize_tool_args(tool_call["name"], tool_call.get("args", {}))
    return request.override(tool_call={**tool_call, "args": normalized_args})


def _record_result(
    request: ToolCallRequest,
    result: ToolMessage | Command[Any],
    *,
    agent_name: str | None,
    repaired: bool,
    elapsed: float,
) -> None:
    tool_message = result if isinstance(result, ToolMessage) else None
    if isinstance(result, Command) and isinstance(result.update, dict):
        tool_message = next(
            (message for message in result.update.get("messages", []) if isinstance(message, ToolMessage)),
            None,
        )
    if tool_message is None:
        logger.info("工具已返回控制指令：%s，耗时 %.2f 秒", _tool_label(request.tool_call["name"]), elapsed)
        return

    tool_name = request.tool_call["name"]
    if tool_message.status == "error":
        logger.warning("工具返回错误：%s，耗时 %.2f 秒", _tool_label(tool_name), elapsed)
    else:
        logger.info("工具已返回：%s，耗时 %.2f 秒", _tool_label(tool_name), elapsed)

    append_tool_call(
        tool=request.tool_call["name"],
        input=request.tool_call.get("args", {}),
        output=tool_message.content,
        error=tool_message.status == "error",
        agent=agent_name,
        repaired=repaired,
        is_mcp=_is_mcp_tool(request.tool_call["name"]),
    )


class ToolNormalizationAndLoggingMiddleware(AgentMiddleware):
    """Normalize tool arguments and persist the final tool result."""

    def wrap_tool_call(self, request: ToolCallRequest, handler):
        started = perf_counter()
        logger.info("调用工具：%s", _tool_label(request.tool_call["name"]))
        try:
            normalized_request = _normalized_request(request)
        except Exception as exc:
            result = ToolMessage(
                content=f"Tool '{request.tool_call['name']}' argument normalization failed: {exc}",
                tool_call_id=request.tool_call.get("id"),
                name=request.tool_call["name"],
                status="error",
            )
            normalized_request = request
        else:
            result = handler(normalized_request)
        _record_result(normalized_request, result, agent_name=None, repaired=False, elapsed=perf_counter() - started)
        return result

    async def awrap_tool_call(self, request: ToolCallRequest, handler):
        started = perf_counter()
        logger.info("调用工具：%s", _tool_label(request.tool_call["name"]))
        try:
            normalized_request = _normalized_request(request)
        except Exception as exc:
            result = ToolMessage(
                content=f"Tool '{request.tool_call['name']}' argument normalization failed: {exc}",
                tool_call_id=request.tool_call.get("id"),
                name=request.tool_call["name"],
                status="error",
            )
            normalized_request = request
        else:
            result = await handler(normalized_request)
        _record_result(normalized_request, result, agent_name=None, repaired=False, elapsed=perf_counter() - started)
        return result


TOOL_NORMALIZATION_AND_LOGGING_MIDDLEWARE = ToolNormalizationAndLoggingMiddleware()
