"""将 LangGraph 事件转换为单轮可见输出，按模型调用合并分块和完整消息。"""

import logging
from collections.abc import Iterator
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from app.core.logging import get_logger
from app.services.llm.tokens import TokenAccumulator
from app.services.middleware.notifying_summarization import MAX_CONTEXT_TOKENS
from app.services.utils.messages import (
    THINKING_TYPES,
    extract_latest_final_ai_text,
    extract_tagged_thinking_content,
    extract_text_content,
    extract_thinking_content,
)

from .events import summarize_custom_event
from .human_input import pending_questions

logger = get_logger(__name__)


def _token_stats(count: int) -> dict:
    return {"type": "token_stats", "current_tokens": count, "max_tokens": MAX_CONTEXT_TOKENS}


class AgentStream:
    """每个请求独享的流式状态。工具执行或重试时丢弃尚未确认的回答。"""

    def __init__(self, *, tool_log: list[dict], show_thinking: bool, mcp_tool_names: set[str]) -> None:
        self.tool_log = tool_log
        self.show_thinking = show_thinking
        self.mcp_tool_names = mcp_tool_names
        self.has_tool_result = bool(tool_log)
        self.waiting_for_user = False
        self.tokens = TokenAccumulator()
        self._completed_ids: set[str] = set()
        self._reasoning_ids: set[str] = set()
        self._pending_text: list[str] = []
        self._visible_text: list[str] = []
        self._model_messages: list[AIMessage] = []
        self._subagent_results: list[str] = []

    @property
    def assistant_content(self) -> str:
        """长期记忆优先使用用户实际看到的文本。"""
        return (
            "".join(self._visible_text).strip()
            or extract_latest_final_ai_text(self._model_messages)
            or "".join(self._subagent_results).strip()
        )

    def feed(self, kind: str, chunk: Any) -> Iterator[dict]:
        if kind == "custom":
            yield from self._custom(chunk)
        elif kind == "updates" and isinstance(chunk, dict):
            yield from self._update(chunk)
        elif kind == "messages" and chunk:
            message, metadata = chunk
            if isinstance(message, ToolMessage):
                yield from self._tool_result(message)
            elif metadata.get("langgraph_node") == "model":
                # AIMessageChunk 也是 AIMessage，必须先处理增量。
                if isinstance(message, AIMessageChunk):
                    yield from self._chunk(message)
                elif isinstance(message, AIMessage):
                    yield from self._complete(message)

    def _update(self, update: dict) -> Iterator[dict]:
        if update.get("__interrupt__"):
            pending = pending_questions(update["__interrupt__"])
            if pending:
                self.waiting_for_user = True
                questions = pending["questions"]
                logger.info("调用工具：向用户提问（ask_user），等待回答 %d 个问题", len(questions))
                self._visible_text.append("\n".join(item["question"] for item in questions))
                self.tool_log.extend(
                    {"tool": "ask_user", "input": item, "output": None, "status": "waiting"} for item in questions
                )
                yield pending

        # LangGraph 有时只在节点更新中发送最终消息。与 messages 通道按消息 ID 去重。
        model = update.get("model")
        if isinstance(model, dict):
            for message in reversed(model.get("messages") or []):
                if isinstance(message, AIMessage) and not isinstance(message, AIMessageChunk):
                    yield from self._complete(message)
                    break

    def _custom(self, chunk: Any) -> Iterator[dict]:
        if not chunk:
            return
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("[Agent] 事件: %s", summarize_custom_event(chunk))
        if not isinstance(chunk, dict):
            yield {"type": "status", "content": str(chunk)}
            return
        if chunk.get("modelRetry"):
            self._discard_attempt()
        if self.show_thinking or chunk.get("type") != "thinking":
            yield chunk

    def _discard_attempt(self) -> None:
        self._pending_text.clear()
        self.tokens.commit()

    def _tool_result(self, message: ToolMessage) -> Iterator[dict]:
        self._discard_attempt()
        self.has_tool_result = True
        content = message.content
        if message.name == "run_sub_agent" and isinstance(content, str):
            if content.startswith("Sub-agent execution failed"):
                yield {"type": "status", "content": content}
            elif content:
                self._subagent_results.append(content)
        elif message.name in self.mcp_tool_names:
            logger.debug("[Agent] MCP 工具 %s 返回类型: %s", message.name, type(content).__name__)

    def _chunk(self, message: AIMessageChunk) -> Iterator[dict]:
        count = self.tokens.add_chunk(message)
        if count > 0:
            yield _token_stats(count)

        is_tool_call = message.tool_call_chunks or message.tool_calls
        if self.show_thinking:
            reasoning = [message.additional_kwargs.get("reasoning_content")]
            if isinstance(message.content, list):
                reasoning.extend(
                    extract_thinking_content(block)
                    for block in message.content
                    if isinstance(block, dict) and block.get("type") in THINKING_TYPES
                )
            if not is_tool_call:
                reasoning.append(extract_tagged_thinking_content(message.content))
            for text in reasoning:
                if text:
                    if message.id:
                        self._reasoning_ids.add(message.id)
                    yield {"type": "thinking", "content": text}

        if is_tool_call:
            self._pending_text.clear()
        else:
            text = extract_text_content(message.content)
            if text:
                self._pending_text.append(text)

    def _complete(self, message: AIMessage) -> Iterator[dict]:
        if message.id:
            if message.id in self._completed_ids:
                return
            self._completed_ids.add(message.id)
        self._model_messages.append(message)
        count = self.tokens.commit(message)
        if count > 0:
            yield _token_stats(count)
        if message.tool_calls:
            self._pending_text.clear()
            return

        show_thinking = self.show_thinking and message.id not in self._reasoning_ids
        if isinstance(message.content, list):
            for block in message.content:
                if not isinstance(block, dict):
                    continue
                block_type = str(block.get("type", "")).lower()
                if block_type in THINKING_TYPES and show_thinking:
                    thinking = extract_thinking_content(block)
                    if thinking:
                        yield {"type": "thinking", "content": thinking}
                elif block_type in {"text", "output_text"}:
                    raw_text = block.get("text", "") or block.get("content", "")
                    yield from self._text(raw_text, show_thinking=show_thinking)
        else:
            yield from self._text(message.content, show_thinking=show_thinking, use_pending=True)

    def _text(self, content: Any, *, show_thinking: bool, use_pending: bool = False) -> Iterator[dict]:
        if show_thinking:
            thinking = extract_tagged_thinking_content(content)
            if thinking:
                yield {"type": "thinking", "content": thinking}
        text = extract_text_content(content)
        if not text and use_pending:
            text = "".join(self._pending_text).strip()
        if text:
            self._pending_text.clear()
            self._visible_text.append(text)
            yield {"type": "text", "content": text}

    def finish(self) -> Iterator[dict]:
        """某些兼容接口只返回分块。正常结束时再提交剩余文本。"""
        if self._pending_text:
            yield from self._text("", show_thinking=False, use_pending=True)
