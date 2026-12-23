"""工具回调等待机制（WebSocket 工具回传队列）。"""

import asyncio
import contextvars
import threading
from contextlib import suppress

from app.core.logging import get_logger
from app.services.documents.image_storage import persist_inline_images

logger = get_logger(__name__)

# 存储每个会话的等待队列：{chat_id: asyncio.Queue}
_pending_tool_requests: dict[str, asyncio.Queue] = {}
# 存储每个会话的事件循环引用（供 tool 在同步线程中回到异步）
_pending_loops: dict[str, asyncio.AbstractEventLoop] = {}
# Request IDs keep concurrent reads and document mutations paired with their editor responses.
_pending_tool_response_waiters: dict[str, dict[str, asyncio.Future]] = {}
_pending_tool_response_backlog: dict[str, dict[str, dict]] = {}
# 存储每个会话的停止状态（用户点击停止后置为 True）
_stop_requested_sessions: set[str] = set()
# Per-request cancellation events. A WebSocket may reuse one chat_id for
# several sequential requests, so the event is replaced for each request and
# an old request can never be resumed by clearing the shared stop set.
_stop_events: dict[str, threading.Event] = {}
# 当前线程使用的 chat_id（通过 contextvars 传递到 tool 函数中）
_current_chat_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("_current_chat_id", default=None)
# Worker threads inherit this event even after the socket's registry is cleaned up.
_current_stop_event: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar(
    "_current_stop_event", default=None
)
# 当前线程使用的模型名（供子智能体继承主智能体的模型）
_current_model_name: contextvars.ContextVar[str | None] = contextvars.ContextVar("_current_model_name", default=None)
# 当前线程请求上下文（供工具获取文档元信息/范围等）
_current_request_context: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "_current_request_context", default=None
)


def create_tool_request(chat_id: str) -> asyncio.Queue:
    """为一个会话创建等待队列。"""
    q = asyncio.Queue()
    _pending_tool_requests[chat_id] = q
    _pending_tool_response_waiters[chat_id] = {}
    _pending_tool_response_backlog[chat_id] = {}
    _stop_requested_sessions.discard(chat_id)
    return q


def register_loop(chat_id: str, loop: asyncio.AbstractEventLoop):
    """注册会话使用的事件循环（供 tool 函数中跨线程调用）。"""
    _pending_loops[chat_id] = loop


def cleanup_tool_request(chat_id: str):
    """清理本轮队列；仍在退出的同步工具通过上下文中的停止事件保持取消状态。"""
    _pending_tool_requests.pop(chat_id, None)
    _pending_loops.pop(chat_id, None)
    waiters = _pending_tool_response_waiters.pop(chat_id, {})
    for waiter in waiters.values():
        if not waiter.done():
            waiter.cancel()
    _pending_tool_response_backlog.pop(chat_id, None)
    _stop_requested_sessions.discard(chat_id)


def register_stop_event(chat_id: str, event: threading.Event) -> None:
    """Register the cancellation event belonging to one agent invocation."""
    _stop_events[chat_id] = event


def unregister_stop_event(chat_id: str, event: threading.Event) -> None:
    """Remove an event only when it is still the current request event."""
    if _stop_events.get(chat_id) is event:
        _stop_events.pop(chat_id, None)


def request_stop(chat_id: str):
    """标记会话停止，并唤醒可能正在等待前端回传的工具调用。"""
    _stop_requested_sessions.add(chat_id)
    event = _stop_events.get(chat_id)
    if event is not None:
        event.set()
    q = _pending_tool_requests.get(chat_id)
    loop = _pending_loops.get(chat_id)
    if q and loop:
        with suppress(Exception):
            asyncio.run_coroutine_threadsafe(q.put({"type": "stop", "error": "stopped_by_user"}), loop)
    if loop:

        async def stop_correlated_waiters():
            for waiter in _pending_tool_response_waiters.get(chat_id, {}).values():
                if not waiter.done():
                    waiter.set_result({"type": "stop", "error": "stopped_by_user"})

        with suppress(Exception):
            asyncio.run_coroutine_threadsafe(stop_correlated_waiters(), loop)


def clear_stop(chat_id: str):
    """清除会话停止标记（用于下一次新请求）。"""
    _stop_requested_sessions.discard(chat_id)


def is_stop_requested(chat_id: str | None) -> bool:
    """判断会话是否收到停止请求。"""
    event = _current_stop_event.get() if chat_id == _current_chat_id.get() else None
    return bool(chat_id) and (chat_id in _stop_requested_sessions or (event is not None and event.is_set()))


async def submit_tool_response(chat_id: str, data: dict):
    """前端通过 WebSocket 回传工具结果时调用。"""
    if chat_id not in _pending_tool_requests or is_stop_requested(chat_id):
        # 停止后忽略迟到的工具回包，避免再次唤醒 agent 流程
        logger.debug(f"[ToolCallback] ⛔ 忽略回传（已停止）session={chat_id}")
        return
    try:
        data = await asyncio.to_thread(persist_inline_images, data)
    except (ValueError, OSError) as exc:
        data = {
            "type": data.get("type"),
            "requestId": data.get("requestId"),
            "success": False,
            "requiresRead": True,
            "error": f"保存文档图片失败: {exc}",
        }
    if chat_id not in _pending_tool_requests or is_stop_requested(chat_id):
        return
    request_id = str(data.get("requestId") or "").strip() if isinstance(data, dict) else ""
    if request_id:
        waiter = _pending_tool_response_waiters.get(chat_id, {}).get(request_id)
        if waiter and not waiter.done():
            waiter.set_result(data)
        else:
            _pending_tool_response_backlog.setdefault(chat_id, {})[request_id] = data
        return

    q = _pending_tool_requests.get(chat_id)
    if q:
        data_type = data.get("type", "?") if isinstance(data, dict) else type(data).__name__
        logger.debug(f"[ToolCallback] 放入队列 session={chat_id}, type={data_type}, 队列大小={q.qsize() + 1}")
        await q.put(data)
    else:
        logger.warning(f"[ToolCallback] ⚠️ 找不到 session {chat_id} 的等待队列")


async def wait_for_tool_response(chat_id: str, request_id: str, timeout: float = 60) -> dict:
    """Wait for one frontend response correlated by requestId."""
    backlog = _pending_tool_response_backlog.setdefault(chat_id, {})
    existing = backlog.pop(request_id, None)
    if existing is not None:
        return existing

    loop = asyncio.get_running_loop()
    waiter = loop.create_future()
    waiters = _pending_tool_response_waiters.setdefault(chat_id, {})
    waiters[request_id] = waiter
    try:
        return await asyncio.wait_for(waiter, timeout=timeout)
    finally:
        waiters.pop(request_id, None)


def bind_tool_context(*, model_name: str, stop_event: threading.Event, request_context: dict) -> None:
    """在本轮独立的图执行任务中绑定上下文，线程池中的工具继承这些值。"""
    _current_chat_id.set(request_context["chat_id"])
    _current_model_name.set(model_name)
    _current_stop_event.set(stop_event)
    _current_request_context.set(request_context)


def has_active_chat() -> bool:
    chat_id = _current_chat_id.get()
    return bool(chat_id) and not is_stop_requested(chat_id)


def wait_for_frontend_response(request_id: str, timeout: float = 60) -> dict | None:
    """Wait synchronously for a requestId-correlated frontend tool result."""
    chat_id = _current_chat_id.get(None)
    if not chat_id or is_stop_requested(chat_id):
        return None
    loop = _pending_loops.get(chat_id)
    if not loop:
        return None
    future = asyncio.run_coroutine_threadsafe(
        wait_for_tool_response(chat_id, request_id, timeout=timeout),
        loop,
    )
    try:
        return future.result(timeout=timeout + 5)
    except TimeoutError:
        logger.warning("[DocumentTool] ⏰ 等待前端操作结果超时 requestId=%s", request_id)
        return None
    except Exception as exc:
        logger.error("[DocumentTool] ❌ 等待前端操作结果失败 requestId=%s: %s", request_id, exc)
        return None


def wait_for_search_response(timeout: float = 30) -> dict | None:
    """旧版搜索协议没有 requestId，只从当前会话的独立队列读取。"""
    chat_id = _current_chat_id.get()
    if is_stop_requested(chat_id):
        return {"type": "stop", "error": "stopped_by_user"}
    if not chat_id:
        return None
    queue = _pending_tool_requests.get(chat_id)
    loop = _pending_loops.get(chat_id)
    if queue is None or loop is None:
        return None
    future = asyncio.run_coroutine_threadsafe(asyncio.wait_for(queue.get(), timeout=timeout), loop)
    return future.result(timeout=timeout + 5)
