"""Retry a failed model invocation without replaying the graph or its tools."""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress

import httpx
from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langgraph.config import get_stream_writer

from app.core.logging import get_logger
from app.services.middleware.document_view import DocumentViewError
from app.services.tools.callback import _current_chat_id, is_stop_requested
from app.services.utils import _get_env_float, _get_env_int

logger = get_logger(__name__)
MODEL_STREAM_MAX_RETRIES = _get_env_int("WORDAGENT_MODEL_STREAM_MAX_RETRIES", 5)
MODEL_STREAM_RETRY_DELAY = _get_env_float("WORDAGENT_MODEL_STREAM_RETRY_DELAY", 0.8)


def is_transient_model_error(exc: Exception) -> bool:
    """Only retry transient model transport/availability errors, not bad requests."""
    if isinstance(exc, DocumentViewError):
        return False
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    text = str(exc).lower()
    if status in (400, 401, 402, 403, 404, 413, 422, 429):
        return False
    if any(
        signal in text
        for signal in (
            "invalid api key",
            "insufficient balance",
            "unauthorized",
            "forbidden",
            "rate limit",
            "context_length",
            "context length",
            "too many tokens",
            "maximum context",
            "exceeds context",
            "token limit",
            "invalid tool call",
            "error code: 400",
            "error code: 401",
            "error code: 402",
            "error code: 403",
            "error code: 404",
            "error code: 413",
            "error code: 422",
            "error code: 429",
        )
    ):
        return False
    if "413" in text:
        # Keep context/request-size recovery out of transport retry.
        return False
    if status in (408, 500, 502, 503, 504):
        return True
    if isinstance(
        exc, TimeoutError | ConnectionError | httpx.TimeoutException | httpx.NetworkError | httpx.RemoteProtocolError
    ):
        return True
    if type(exc).__name__.lower() in {
        "apitimeouterror",
        "apiconnectionerror",
        "openaistreamservererror",
        "openairesponsesservererror",
        "openaitimeouterror",
        "modeltimeouterror",
    }:
        return True
    return any(
        signal in text
        for signal in (
            "incomplete chunked read",
            "peer closed connection",
            "server disconnected",
            "stream disconnected before completion",
            "stream closed before response.completed",
            "connection reset",
            "read timeout",
            "remoteprotocolerror",
            "connection aborted",
            "connection refused",
            "request timed out",
            "connection timed out",
        )
    )


def _stopped() -> bool:
    return is_stop_requested(_current_chat_id.get(None))


def _emit_status(content: str, *, retry: bool = False, attempt: int = 0, max_retries: int = 0) -> None:
    event = {"type": "status", "content": content}
    if retry:
        event.update(modelRetry=True, attempt=attempt, maxRetries=max_retries)
    with suppress(RuntimeError):
        get_stream_writer()(event)


class ModelStreamRetryMiddleware(AgentMiddleware):
    """Retry the same ModelRequest, never the user turn or ToolNode.

    A failed streaming response has not returned a completed AIMessage to
    the graph, so no tool call produced by that attempt can execute. Earlier
    tool messages remain in the unchanged request and must not be replayed.
    """

    def __init__(
        self,
        *,
        max_retries: int = MODEL_STREAM_MAX_RETRIES,
        retry_delay: float = MODEL_STREAM_RETRY_DELAY,
    ) -> None:
        if max_retries < 0 or retry_delay < 0:
            raise ValueError("Model retry count and delay must be nonnegative.")
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def _notify_retry(self, attempt: int, exc: Exception) -> None:
        logger.warning(
            "模型流式调用中断，仅重试当前模型请求（第 %d/%d 次）：%s",
            attempt,
            self.max_retries,
            exc,
        )
        _emit_status(
            f"⚠️ 模型连接中断，正在重试当前模型请求（第 {attempt}/{self.max_retries} 次）",
            retry=True,
            attempt=attempt,
            max_retries=self.max_retries,
        )

    @staticmethod
    def _notify_success() -> None:
        logger.info("当前模型请求重试成功，继续执行")
        _emit_status("✅ 模型请求已恢复，继续执行")

    def wrap_model_call(self, request: ModelRequest, handler):
        for attempt in range(self.max_retries + 1):
            try:
                response = handler(request)
            except Exception as exc:
                if attempt >= self.max_retries or _stopped() or not is_transient_model_error(exc):
                    raise
                self._notify_retry(attempt + 1, exc)
                time.sleep(self.retry_delay)
                if _stopped():
                    raise
            else:
                if attempt:
                    self._notify_success()
                return response

    async def awrap_model_call(self, request: ModelRequest, handler):
        for attempt in range(self.max_retries + 1):
            try:
                response = await handler(request)
            except Exception as exc:
                if attempt >= self.max_retries or _stopped() or not is_transient_model_error(exc):
                    raise
                self._notify_retry(attempt + 1, exc)
                await asyncio.sleep(self.retry_delay)
                if _stopped():
                    raise
            else:
                if attempt:
                    self._notify_success()
                return response
