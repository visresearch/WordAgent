"""解析不同模型的文本、思考块与最终回答。"""

import re
from typing import Any

from langchain_core.messages import AIMessage

THINKING_TYPES = frozenset({"thinking", "reasoning", "reasoning_content", "summary_text"})

_THINK_TAG_RE = re.compile(r"<think(?:ing)?\b[^>]*>(.*?)</think(?:ing)?>", re.IGNORECASE | re.DOTALL)
_OPEN_THINK_TAG_RE = re.compile(r"<think(?:ing)?\b[^>]*>(.*)$", re.IGNORECASE | re.DOTALL)
_CLOSE_THINK_TAG_RE = re.compile(r"</think(?:ing)?>", re.IGNORECASE)


def _split_tagged_thinking_text(text: str) -> tuple[str, str]:
    """Split inline <think>...</think> text from visible assistant content."""
    if not text:
        return "", ""

    thinking_parts: list[str] = []

    def _collect(match: re.Match) -> str:
        inner = match.group(1).strip()
        if inner:
            thinking_parts.append(inner)
        return ""

    visible = _THINK_TAG_RE.sub(_collect, text)
    open_match = _OPEN_THINK_TAG_RE.search(visible)
    if open_match:
        inner = open_match.group(1).strip()
        if inner:
            thinking_parts.append(inner)
        visible = visible[: open_match.start()]

    visible = _CLOSE_THINK_TAG_RE.sub("", visible)
    thinking = "\n".join(part for part in thinking_parts if part).strip()
    return visible, thinking


def extract_text_content(content: Any) -> str:
    """将 LLM 消息内容统一转换为纯文本，并剥离内联 thinking 标签。"""
    if content is None:
        return ""

    if isinstance(content, str):
        visible, _thinking = _split_tagged_thinking_text(content)
        return visible

    if isinstance(content, dict):
        if content.get("type") in THINKING_TYPES:
            return ""
        text = content.get("text")
        if isinstance(text, str):
            return extract_text_content(text)
        fallback = content.get("content")
        return extract_text_content(fallback) if isinstance(fallback, str) else ""

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            item_text = extract_text_content(item)
            if item_text:
                parts.append(item_text)
        return "".join(parts)

    return ""


def extract_tagged_thinking_content(content: Any) -> str:
    """Extract inline <think>...</think> content from plain text blocks."""
    if content is None:
        return ""
    if isinstance(content, str):
        _visible, thinking = _split_tagged_thinking_text(content)
        return thinking
    if isinstance(content, dict):
        text = content.get("text")
        if isinstance(text, str):
            return extract_tagged_thinking_content(text)
        fallback = content.get("content")
        return extract_tagged_thinking_content(fallback) if isinstance(fallback, str) else ""
    if isinstance(content, list):
        parts = [extract_tagged_thinking_content(item) for item in content]
        return "\n".join(part for part in parts if part)
    return ""


def extract_latest_final_ai_text(messages: list) -> str:
    """
    从对话消息中提取最后一条“最终回答”文本。

    规则：
    - 只看 AIMessage
    - 忽略仍在发起工具调用的中间 AIMessage（tool_calls 非空）
    - 取最后一条非空文本
    """
    for msg in reversed(messages):
        if not isinstance(msg, AIMessage):
            continue

        tool_calls = getattr(msg, "tool_calls", None)
        if isinstance(tool_calls, list) and tool_calls:
            continue

        text = extract_text_content(getattr(msg, "content", "")).strip()
        if text:
            return text

    return ""


def extract_thinking_content(content: Any) -> str:
    """提取 thinking/reasoning 内容，兼容 Claude 与 OpenAI 常见结构。"""
    if content is None:
        return ""

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            item_text = extract_thinking_content(item)
            if item_text:
                parts.append(item_text)
        return "".join(parts)

    if not isinstance(content, dict):
        return ""

    block_type = str(content.get("type", "")).lower()

    if block_type == "thinking":
        for key in ("thinking", "text", "content"):
            val = content.get(key)
            if isinstance(val, str) and val:
                return val

    if block_type in {"reasoning", "reasoning_content", "summary_text"}:
        for key in ("reasoning", "text", "content"):
            val = content.get(key)
            if isinstance(val, str) and val:
                return val

        summary = content.get("summary")
        if summary is not None:
            summary_text = extract_thinking_content(summary)
            if summary_text:
                return summary_text

    reasoning = content.get("reasoning")
    if isinstance(reasoning, str) and reasoning:
        return reasoning

    summary = content.get("summary")
    if summary is not None:
        return extract_thinking_content(summary)

    return ""
