"""合并模型增量和最终响应的 token 用量。"""

from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.messages.utils import count_tokens_approximately


def safe_token_count(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def latest_input_tokens(messages: list, *, since_summary: bool = False) -> tuple[int, int] | None:
    """返回最近一次有效模型输入用量及其消息位置，压缩后校准时仅看新历史。"""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if since_summary and getattr(message, "additional_kwargs", {}).get("lc_source") == "summarization":
            break
        if isinstance(message, AIMessage) and isinstance(message.usage_metadata, dict):
            tokens = safe_token_count(message.usage_metadata.get("input_tokens"))
            if tokens > 0:
                return index, tokens
    return None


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
        "input_tokens": safe_token_count(usage.get("input_tokens", usage.get("prompt_tokens", 0))),
        "output_tokens": safe_token_count(usage.get("output_tokens", usage.get("completion_tokens", 0))),
        "cached_tokens": next((safe_token_count(v) for v in cached_candidates if v is not None), 0),
    }


def message_token_usage(message: BaseMessage) -> dict[str, int]:
    """Merge normalized and provider-specific raw usage from a streamed message."""
    result = normalize_usage_metadata(getattr(message, "usage_metadata", None))
    response_metadata = getattr(message, "response_metadata", None)
    if not isinstance(response_metadata, dict):
        return result
    for field in ("raw_token_usage", "token_usage", "usage"):
        fallback = normalize_usage_metadata(response_metadata.get(field))
        for key in result:
            if result[key] <= 0 and fallback[key] > 0:
                result[key] = fallback[key]
    return result


class TokenAccumulator:
    """同一模型调用优先使用完整消息的计数，缺失字段由分块补齐。"""

    def __init__(self) -> None:
        self._total = normalize_usage_metadata(None)
        self._pending = normalize_usage_metadata(None)

    def add_chunk(self, chunk: AIMessageChunk) -> int:
        usage = message_token_usage(chunk)
        for key in self._pending:
            self._pending[key] += usage[key]
        return usage["input_tokens"]

    def commit(self, message: AIMessage | None = None) -> int:
        """模型完成、重试或进入工具步骤时，结算上一轮的增量。"""
        usage = message_token_usage(message) if message is not None else normalize_usage_metadata(None)
        for key in self._total:
            self._total[key] += usage[key] or self._pending[key]
            self._pending[key] = 0
        return usage["input_tokens"]

    def totals(self, messages: list[BaseMessage], assistant_content: str) -> dict[str, int]:
        result = {key: self._total[key] + self._pending[key] for key in self._total}
        if result["input_tokens"] <= 0:
            result["input_tokens"] = count_tokens_approximately(messages, use_usage_metadata_scaling=False)
        if result["output_tokens"] <= 0 and assistant_content:
            result["output_tokens"] = count_tokens_approximately(
                [AIMessage(content=assistant_content)], use_usage_metadata_scaling=False
            )
        return result
