"""Attach bounded page previews and recover from stalled vision model calls."""

import asyncio
import time
from contextlib import suppress
from pathlib import Path

from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.callbacks import BaseCallbackHandler, BaseCallbackManager
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.config import get_stream_writer

from app.core.logging import get_logger
from app.services.document_view import MAX_VISION_IMAGES, document_view_image_block

logger = get_logger(__name__)
VISION_FIRST_TOKEN_TIMEOUT_SECONDS = 45.0
VISION_STREAM_IDLE_TIMEOUT_SECONDS = 90.0
_VISION_BLOCK = "image"


def _with_document_views(request: ModelRequest, max_images: int = MAX_VISION_IMAGES) -> ModelRequest:
    results = []
    for message in reversed(request.messages):
        if not isinstance(message, ToolMessage):
            break
        if message.name == "view_document" and isinstance(message.artifact, dict):
            results.append(message.artifact)
    if not results:
        return request

    profile = request.model.profile or {}
    if profile.get("image_inputs") is False:
        notice = HumanMessage(
            content="This model does not accept images. The rendered page PNG paths are in the tool result."
        )
        return request.override(messages=[*request.messages, notice])

    # Some providers only allow text in tool messages. Images use the user
    # role after the complete tool-result group, with paths beside each image.
    content = [{"type": "text", "text": "Inspect the attached document images."}]
    attached = 0
    omitted = 0
    for artifact in reversed(results):
        for label, saved_path in artifact.get("images", []):
            if attached >= max_images:
                omitted += 1
                continue
            try:
                image = document_view_image_block(Path(saved_path))
            except (OSError, ValueError):
                content.append({"type": "text", "text": f"{label}: image unavailable at {saved_path}."})
            else:
                content.extend([{"type": "text", "text": f"{label}. Saved PNG: {saved_path}"}, image])
                attached += 1
    if omitted:
        content.append(
            {
                "type": "text",
                "text": (
                    f"Only {attached} image(s) are attached to this model call; {omitted} more were rendered "
                    "as PNGs at the paths in the tool results. Do not claim to have visually inspected omitted pages. "
                    f"If needed, request at most {max_images} representative page(s) per call, not in parallel."
                ),
            }
        )
    return request.override(messages=[*request.messages, HumanMessage(content=content)])


def _attached_images(original: ModelRequest, updated: ModelRequest) -> list[dict]:
    if updated is original or not updated.messages:
        return []
    content = updated.messages[-1].content
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict) and block.get("type") == _VISION_BLOCK]


class _FirstResponseObserver(BaseCallbackHandler):
    """Track any model stream output so retries cannot replay a partial response."""

    run_inline = True

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.event = asyncio.Event()
        self.seen = False
        self.last_activity = 0.0

    def on_llm_new_token(self, token: str, **kwargs) -> None:
        # Responses/compatible proxies may send empty role, reasoning-start, or
        # usage-only chunks immediately, long before any actual model output.
        # These must not disarm the first-response watchdog.
        message = getattr(kwargs.get("chunk"), "message", None)
        if not (
            _has_output(token)
            or _has_output(getattr(message, "content", None))
            or _has_output(getattr(message, "additional_kwargs", None))
            or any(
                _has_output(call.get("name")) or _has_output(call.get("args")) or _has_output(call.get("id"))
                for call in getattr(message, "tool_call_chunks", [])
            )
        ):
            return
        # Actual reasoning and tool-call deltas can also have surfaced to the user.
        self.seen = True
        self.last_activity = time.monotonic()
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.event.set)


def _has_output(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(_has_output(item) for item in value)
    if isinstance(value, dict):
        return any(
            _has_output(value.get(key))
            for key in (
                "text",
                "content",
                "thinking",
                "reasoning",
                "reasoning_content",
                "summary",
                "tool_calls",
                "function_call",
                "function",
                "name",
                "arguments",
            )
        )
    return False


def _with_observer(request: ModelRequest, observer: _FirstResponseObserver) -> ModelRequest:
    existing = request.model.callbacks
    if isinstance(existing, BaseCallbackManager):
        callbacks = existing.copy()
        callbacks.add_handler(observer, inherit=False)
    else:
        callbacks = [*(existing or []), observer]
    return request.override(model=request.model.model_copy(update={"callbacks": callbacks}))


class _VisionRetryError(Exception):
    """A vision request failed before producing any model output."""


class _VisionInterruptedError(RuntimeError):
    """A partial response cannot be safely replayed as a new model invocation."""


def _is_recoverable_vision_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status in (401, 402, 403, 429):
        return False
    text = str(exc).lower()
    if status in (408, 413, 502, 503, 504):
        return True
    if isinstance(exc, TimeoutError | ConnectionError) or any(
        name in type(exc).__name__.lower()
        for name in ("timeout", "connectionerror", "transporterror", "remoteprotocolerror")
    ):
        return True
    if any(
        signal in text
        for signal in (
            "stream disconnected",
            "stream closed",
            "incomplete chunked read",
            "server disconnected",
            "connection reset",
            "read timeout",
            "timed out",
        )
    ):
        return True
    return "image" in text and any(
        signal in text
        for signal in (
            "unsupported",
            "not supported",
            "invalid",
            "too large",
            "does not support",
        )
    )


async def _call_vision(request: ModelRequest, handler, timeout: float, idle_timeout: float):
    """Bound time to actual first output and later silence, not total generation time."""
    observer = _FirstResponseObserver()
    observed = _with_observer(request, observer)
    call = asyncio.create_task(handler(observed))
    started = time.monotonic()
    try:
        while True:
            observer.event.clear()
            deadline = (observer.last_activity + idle_timeout) if observer.seen else (started + timeout)
            progress = asyncio.create_task(observer.event.wait())
            try:
                done, _ = await asyncio.wait(
                    (call, progress),
                    timeout=max(0, deadline - time.monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if call in done or call.done():
                    return await call
                if progress in done or (observer.seen and observer.last_activity + idle_timeout > time.monotonic()):
                    continue
            finally:
                progress.cancel()
                await asyncio.gather(progress, return_exceptions=True)
            # Cancel and await the abandoned invocation before considering a retry.
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
            if observer.seen:
                raise _VisionInterruptedError("图片模型已开始输出但随后长时间无响应，已停止本次调用以避免重复输出。")
            raise _VisionRetryError(f"图片模型请求 {timeout:g} 秒内未返回有效响应")
    except (_VisionRetryError, _VisionInterruptedError):
        raise
    except Exception as exc:
        if not observer.seen and _is_recoverable_vision_error(exc):
            raise _VisionRetryError(f"图片模型请求失败：{type(exc).__name__}") from exc
        raise
    finally:
        if not call.done():
            call.cancel()
        await asyncio.gather(call, return_exceptions=True)


def _text_only_request(request: ModelRequest) -> ModelRequest:
    """Keep original page paths and text evidence; do not enter another vision retry loop."""
    tools = [
        tool
        for tool in request.tools
        if (tool.get("name") if isinstance(tool, dict) else getattr(tool, "name", None)) != "view_document"
    ]
    notice = HumanMessage(
        content=(
            "Document page images were rendered but the vision model request failed before any response. "
            "Vision viewing is unavailable for the rest of this user turn. Continue using already read text, "
            "styles and section layout, or read the necessary content. Do not claim visual inspection of the "
            "images. If image evidence is essential and cannot be replaced, disclose that limitation. "
            "The original PNG files remain saved; do not repeat view_document in this turn."
        )
    )
    return request.override(messages=[*request.messages, notice], tools=tools)


def _notify(content: str) -> None:
    logger.warning("%s", content)
    # The middleware can also be used outside a streaming graph.
    with suppress(RuntimeError):
        get_stream_writer()({"type": "status", "content": content})


class DocumentViewMiddleware(AgentMiddleware):
    def __init__(
        self,
        first_token_timeout: float = VISION_FIRST_TOKEN_TIMEOUT_SECONDS,
        idle_timeout: float = VISION_STREAM_IDLE_TIMEOUT_SECONDS,
    ):
        if first_token_timeout <= 0 or idle_timeout <= 0:
            raise ValueError("Vision timeouts must be positive.")
        self.first_token_timeout = first_token_timeout
        self.idle_timeout = idle_timeout
        self._max_images = MAX_VISION_IMAGES
        self._vision_unavailable = False

    def wrap_model_call(self, request: ModelRequest, handler):
        if self._vision_unavailable:
            return handler(_text_only_request(request))
        return handler(_with_document_views(request, self._max_images))

    async def awrap_model_call(self, request: ModelRequest, handler):
        if self._vision_unavailable:
            return await handler(_text_only_request(request))

        updated = await asyncio.to_thread(_with_document_views, request, self._max_images)
        images = _attached_images(request, updated)
        if not images:
            return await handler(updated)

        logger.info(
            "提交文档预览图片 %d 张，Base64 大小约 %.1f KiB",
            len(images),
            sum(len(image.get("base64", "")) for image in images) / 1024,
        )
        try:
            return await _call_vision(updated, handler, self.first_token_timeout, self.idle_timeout)
        except _VisionRetryError as exc:
            if len(images) > 1:
                self._max_images = 1
                _notify(f"⚠️ {exc}，改为单张图片重试")
                single = await asyncio.to_thread(_with_document_views, request, self._max_images)
                if _attached_images(request, single):
                    try:
                        return await _call_vision(single, handler, self.first_token_timeout, self.idle_timeout)
                    except _VisionRetryError as retry_error:
                        exc = retry_error
            self._vision_unavailable = True
            _notify(f"⚠️ {exc}，本轮停止图片查看，继续基于文档内容和页面布局分析")
            return await handler(_text_only_request(request))
