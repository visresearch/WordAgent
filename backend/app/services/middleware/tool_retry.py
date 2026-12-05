"""Retry read tools without replaying uncertain document mutations."""

from __future__ import annotations

import json

from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.messages import ToolMessage

from app.core.logging import get_logger
from app.services.utils import _get_env_float, _get_env_int

logger = get_logger(__name__)

_DOCUMENT_MUTATIONS = {
    "create_document",
    "summary_document",
    "set_section_layout",
    "adjust_document",
    "copy_document",
    "edit_document",
    "delete_document",
    "generate_document",
    "insert_break",
}
TOOL_MAX_RETRIES = _get_env_int("WORDAGENT_TOOL_MAX_RETRIES", 2)
TOOL_RETRY_ON_FAILURE = "continue"
TOOL_RETRY_BACKOFF_FACTOR = _get_env_float("WORDAGENT_TOOL_RETRY_BACKOFF_FACTOR", 2.0)
TOOL_RETRY_INITIAL_DELAY = _get_env_float("WORDAGENT_TOOL_RETRY_INITIAL_DELAY", 1.0)
TOOL_RETRY_MAX_DELAY = _get_env_float("WORDAGENT_TOOL_RETRY_MAX_DELAY", 10.0)
TOOL_RETRY_JITTER = True


class MutationSafeToolRetryMiddleware(ToolRetryMiddleware):
    """Read tools may retry; a write exception requires inspection, never replay."""

    @staticmethod
    def _uncertain(request, exc):
        return ToolMessage(
            content=json.dumps(
                {
                    "success": None,
                    "requiresRead": True,
                    "retryable": False,
                    "error": f"写操作异常，未自动重试；请读取目标区域确认实际状态：{exc}",
                },
                ensure_ascii=False,
            ),
            tool_call_id=request.tool_call["id"],
            name=request.tool_call["name"],
            status="error",
        )

    def wrap_tool_call(self, request, handler):
        if request.tool_call["name"] not in _DOCUMENT_MUTATIONS:
            attempts = 0

            def run_attempt(req):
                nonlocal attempts
                attempts += 1
                if attempts > 1:
                    logger.warning("重试工具：%s（第 %d 次调用）", req.tool_call["name"], attempts)
                return handler(req)

            return super().wrap_tool_call(request, run_attempt)
        try:
            return handler(request)
        except Exception as exc:
            return self._uncertain(request, exc)

    async def awrap_tool_call(self, request, handler):
        if request.tool_call["name"] not in _DOCUMENT_MUTATIONS:
            attempts = 0

            async def run_attempt(req):
                nonlocal attempts
                attempts += 1
                if attempts > 1:
                    logger.warning("重试工具：%s（第 %d 次调用）", req.tool_call["name"], attempts)
                return await handler(req)

            return await super().awrap_tool_call(request, run_attempt)
        try:
            return await handler(request)
        except Exception as exc:
            return self._uncertain(request, exc)


# max_retries applies only to non-mutating tools.
TOOL_RETRY_MIDDLEWARE = MutationSafeToolRetryMiddleware(
    max_retries=TOOL_MAX_RETRIES,
    on_failure=TOOL_RETRY_ON_FAILURE,
    backoff_factor=TOOL_RETRY_BACKOFF_FACTOR,
    initial_delay=TOOL_RETRY_INITIAL_DELAY,
    max_delay=TOOL_RETRY_MAX_DELAY,
    jitter=TOOL_RETRY_JITTER,
)
