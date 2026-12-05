"""Hourly and daily token accounting for the latest seven local calendar days."""

from __future__ import annotations

import sqlite3
import threading
import weakref
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert

from app.core.config import get_data_dir
from app.core.db import AsyncSessionLocal
from app.core.logging import get_logger
from app.models.db_models import TokenDaily, TokenWeekly

logger = get_logger(__name__)

_usage_listener_lock = threading.Lock()
_usage_listener_refs: set[weakref.ReferenceType] = set()


def subscribe_token_usage_updates(callback: Callable[[], None]) -> Callable[[], None]:
    """Subscribe to successful usage writes without retaining GUI objects."""
    try:
        callback_ref = weakref.WeakMethod(callback)
    except TypeError:
        callback_ref = weakref.ref(callback)

    with _usage_listener_lock:
        _usage_listener_refs.add(callback_ref)

    def unsubscribe() -> None:
        with _usage_listener_lock:
            _usage_listener_refs.discard(callback_ref)

    return unsubscribe


def _notify_token_usage_updated() -> None:
    callbacks: list[Callable[[], None]] = []
    stale_refs: list[weakref.ReferenceType] = []
    with _usage_listener_lock:
        for callback_ref in _usage_listener_refs:
            callback = callback_ref()
            if callback is None:
                stale_refs.append(callback_ref)
            else:
                callbacks.append(callback)
        for callback_ref in stale_refs:
            _usage_listener_refs.discard(callback_ref)

    for callback in callbacks:
        try:
            callback()
        except Exception:
            logger.exception("通知 Token 仪表盘刷新失败")


def _safe_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def normalize_usage_metadata(usage: dict | None) -> dict[str, int]:
    """Normalize LangChain, OpenAI-compatible and Anthropic token metadata."""
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("input_token_details")
    details = details if isinstance(details, dict) else {}
    prompt_details = usage.get("prompt_tokens_details")
    prompt_details = prompt_details if isinstance(prompt_details, dict) else {}
    detail_cache_values = [
        value for key, value in details.items() if key == "cache_read" or key.endswith("_cache_read")
    ]
    cached_candidates = (
        *detail_cache_values,
        details.get("cache_read_input_tokens"),
        details.get("cached_tokens"),
        prompt_details.get("cached_tokens"),
        usage.get("cache_read_input_tokens"),
        usage.get("prompt_cache_hit_tokens"),
        usage.get("prompt_cache_hit_token_count"),
        usage.get("cache_read_tokens"),
        usage.get("cached_input_tokens"),
        usage.get("cached_content_token_count"),
        usage.get("cached_tokens"),
    )
    return {
        "input_tokens": _safe_int(usage.get("input_tokens", usage.get("prompt_tokens", 0))),
        "output_tokens": _safe_int(usage.get("output_tokens", usage.get("completion_tokens", 0))),
        "cached_tokens": next((_safe_int(v) for v in cached_candidates if v is not None), 0),
    }


async def record_token_usage(*, input_tokens: int, output_tokens: int, cached_tokens: int, **_ignored) -> None:
    """Atomically add one model invocation to the current hour and day."""
    values = {
        "input_tokens": _safe_int(input_tokens),
        "output_tokens": _safe_int(output_tokens),
        "cached_tokens": _safe_int(cached_tokens),
    }
    if not any(values.values()):
        return

    now = datetime.now()
    hour = now.replace(minute=0, second=0, microsecond=0)
    today = now.date()
    try:
        async with AsyncSessionLocal() as db:
            daily = insert(TokenDaily).values(bucket_time=hour, updated_at=now, **values)
            await db.execute(
                daily.on_conflict_do_update(
                    index_elements=[TokenDaily.bucket_time],
                    set_={
                        "input_tokens": TokenDaily.input_tokens + values["input_tokens"],
                        "output_tokens": TokenDaily.output_tokens + values["output_tokens"],
                        "cached_tokens": TokenDaily.cached_tokens + values["cached_tokens"],
                        "updated_at": now,
                    },
                )
            )
            weekly = insert(TokenWeekly).values(usage_date=today, updated_at=now, **values)
            await db.execute(
                weekly.on_conflict_do_update(
                    index_elements=[TokenWeekly.usage_date],
                    set_={
                        "input_tokens": TokenWeekly.input_tokens + values["input_tokens"],
                        "output_tokens": TokenWeekly.output_tokens + values["output_tokens"],
                        "cached_tokens": TokenWeekly.cached_tokens + values["cached_tokens"],
                        "updated_at": now,
                    },
                )
            )
            first_day = today - timedelta(days=6)
            await db.execute(delete(TokenDaily).where(TokenDaily.bucket_time < first_day))
            await db.execute(delete(TokenWeekly).where(TokenWeekly.usage_date < first_day))
            await db.commit()
        _notify_token_usage_updated()
    except Exception:
        logger.exception("保存 token 使用统计失败")


_TOKEN_KEYS = ("inputTokens", "cachedTokens", "outputTokens")


def _usage_rows(connection, tables, *, hourly, cutoff):
    table, column = ("token_daily", "bucket_time") if hourly else ("token_weekly", "usage_date")
    if table not in tables:
        return
    rows = connection.execute(
        f"SELECT {column}, input_tokens, cached_tokens, output_tokens FROM {table} WHERE {column} >= ?",
        (cutoff,),
    )
    for timestamp, total_input, cached, output in rows:
        cached = _safe_int(cached)
        yield (
            datetime.fromisoformat(timestamp),
            {
                "inputTokens": max(0, _safe_int(total_input) - cached),
                "cachedTokens": cached,
                "outputTokens": _safe_int(output),
            },
        )


def query_token_usage_sync(period: str, *, full_day: bool = False) -> dict:
    """Read local hours for today or one total per day for the seven-day view."""
    if period not in {"today", "7d"}:
        raise ValueError("period must be today or 7d")
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = 1 if period == "today" else 7
    start = today - timedelta(days=days - 1)
    if period == "today":
        hours, count = 1, 24 if full_day else now.hour + 1
    else:
        hours, count = 24, days
    step = timedelta(hours=hours)
    points = []
    for index in range(count):
        time = start + index * step
        stamp = time.date().isoformat() if hours == 24 else time.isoformat()
        points.append({"timestamp": stamp, **dict.fromkeys(_TOKEN_KEYS, 0)})

    db_path = get_data_dir() / "wence_ai.db"
    if db_path.exists():
        try:
            uri = f"{db_path.resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as connection:
                connection.execute("BEGIN")
                tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                cutoff = start.date().isoformat()
                for time, usage in _usage_rows(connection, tables, hourly=True, cutoff=cutoff):
                    index = (time - start) // step
                    if 0 <= index < len(points):
                        for key in _TOKEN_KEYS:
                            points[index][key] += usage[key]
                if period == "7d":
                    # The saved day is authoritative, including older days without hourly detail.
                    # Days with only hourly records already contain their sum.
                    for time, usage in _usage_rows(connection, tables, hourly=False, cutoff=cutoff):
                        index = (time - start).days
                        if 0 <= index < count:
                            points[index].update(usage)
        except sqlite3.Error as exc:
            raise RuntimeError("Token 使用数据库读取失败") from exc

    totals = {key: sum(point[key] for point in points) for key in _TOKEN_KEYS}
    return {"range": period, "points": points, "totals": totals}


async def query_token_usage(period: str) -> dict:
    """Read usage without blocking the FastAPI event loop."""
    import asyncio

    return await asyncio.to_thread(query_token_usage_sync, period)
