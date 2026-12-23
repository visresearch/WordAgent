"""LangGraph 会话检查点与同一会话的请求互斥。"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from weakref import WeakValueDictionary

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.core.config import get_wence_data_dir
from app.services.llm.tokens import latest_input_tokens

_THREAD_LOCKS: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def get_checkpoint_db_path() -> Path:
    """返回独立于业务数据库的 LangGraph Checkpoint 文件路径。"""
    data_dir = get_wence_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "langgraph_checkpoints.db"


@asynccontextmanager
async def open_checkpointer() -> AsyncIterator[AsyncSqliteSaver]:
    """在应用生命周期内打开并复用官方异步 SQLite Checkpointer。"""
    async with AsyncSqliteSaver.from_conn_string(str(get_checkpoint_db_path())) as checkpointer:
        yield checkpointer


def build_thread_id(session_id: str) -> str:
    """把业务 Session ID 映射为稳定的 LangGraph thread_id。"""
    return f"session:{session_id}"


def build_thread_config(session_id: str) -> dict:
    """构造访问某个持久会话 Checkpoint 的配置。"""
    return {"configurable": {"thread_id": build_thread_id(session_id)}}


def build_runtime_thread_id(session_id: str | None, chat_id: str | None) -> str:
    """持久会话使用 session_id；无 Session 的连接使用临时 thread_id。"""
    if session_id is not None:
        return build_thread_id(session_id)
    return f"ephemeral:{chat_id or 'anonymous'}"


async def delete_thread(checkpointer, session_id: str) -> None:
    """删除 Session 对应的全部 LangGraph Checkpoint。"""
    await checkpointer.adelete_thread(build_thread_id(session_id))


async def get_thread_token_stats(
    checkpointer,
    session_id: str,
    max_tokens: int,
) -> dict[str, int | float]:
    """从最新 Checkpoint 恢复会话最后一次主模型调用的真实输入 token。"""
    current_tokens = 0
    saved = await checkpointer.aget_tuple(build_thread_config(session_id))
    if saved is not None:
        messages = saved.checkpoint.get("channel_values", {}).get("messages", [])
        latest = latest_input_tokens(messages)
        if latest is not None:
            _, current_tokens = latest

    safe_max_tokens = max(1, int(max_tokens))
    return {
        "current": current_tokens,
        "max": safe_max_tokens,
        "percentage": round(current_tokens / safe_max_tokens * 100, 1),
    }


def get_thread_lock(session_id: str | None, chat_id: str | None) -> asyncio.Lock:
    """返回 thread_id 对应的进程内互斥锁。"""
    thread_id = build_runtime_thread_id(session_id, chat_id)
    lock = _THREAD_LOCKS.get(thread_id)
    if lock is None:
        lock = asyncio.Lock()
        _THREAD_LOCKS[thread_id] = lock
    return lock


@asynccontextmanager
async def single_agent_thread_lock(
    session_id: str | None,
    chat_id: str | None,
) -> AsyncIterator[None]:
    """保证同一持久会话最多运行一个单智能体请求。"""
    async with get_thread_lock(session_id, chat_id):
        yield
