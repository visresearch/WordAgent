"""主 Agent 入口，装配 LangChain 图并管理单轮请求的生命周期。"""

import asyncio
import threading
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress

from langchain.agents import create_agent
from langchain.agents.middleware import AgentState

from app.core.logging import get_logger
from app.services.documents.context import normalize_document_meta
from app.services.llm.client import init_chat_model_with_reasoning, resolve_model
from app.services.memory import build_runtime_thread_id
from app.services.middleware.document_view import DocumentViewError
from app.services.middleware.model_stream_retry import is_transient_model_error
from app.services.tools import callback
from app.services.tools.mcp_tools import build_mcp_tools_prompt, load_mcp_tools
from app.services.tools.python_tools import PythonTool
from app.services.tools.tool_log import build_tool_json, set_current_tool_log

from . import normalize_mode
from .context import build_turn_input
from .events import encode_event
from .middleware import build_agent_middleware
from .prompts import get_core_prompts
from .skills import build_skills_prompt
from .streaming import AgentStream
from .tools import get_base_tools_for_mode, resolve_mcp_tool_names
from .tracing import try_init_langsmith

logger = get_logger(__name__)
_langsmith_enabled = try_init_langsmith()


class WordAgentState(AgentState):
    # Keep the original document/model context while a human clarification is pending.
    request_context: dict


class ContextOverflowError(Exception):
    """单智能体在摘要后仍然超过模型上下文限制。"""


def _is_transient_stream_error(exc: Exception) -> bool:
    """判断是否是可重试的流式网络错误。"""
    return is_transient_model_error(exc)


def _is_context_overflow_error(exc: Exception) -> bool:
    """判断是否是上下文超限错误（413 等）。"""
    if isinstance(exc, DocumentViewError):
        return False
    text = str(exc).lower()
    overflow_signals = ["413", "context_length", "too many tokens", "maximum context", "exceeds context", "token limit"]
    return any(sig in text for sig in overflow_signals)


def _friendly_agent_error_message(exc: Exception) -> str:
    """把常见上游模型错误转换为可操作的用户提示。"""
    if isinstance(exc, DocumentViewError):
        return str(exc)
    text = str(exc)
    lowered = text.lower()
    if "无效工具调用参数" in text or "invalid tool call" in lowered:
        return "模型生成的工具参数格式无效，已自动重新生成；仍失败时请拆分文档内容后重试"
    if "insufficient balance" in lowered or ("402" in lowered and "balance" in lowered):
        return "模型服务余额不足，请充值当前模型供应商账户，或切换到其他可用模型后重试"
    if _is_transient_stream_error(exc):
        return (
            "模型服务的流式连接中途断开，回复未完成。请检查模型供应商或网络代理的连接状态，确认已执行的文档操作后重试。"
        )
    return f"模型调用失败：{text}"


def _build_agent(llm, *, mode: str, base_tools: list, mcp_tools: list, checkpointer):
    tools = base_tools + mcp_tools
    parts = [*get_core_prompts(mode=mode), build_mcp_tools_prompt(mcp_tools), build_skills_prompt()]
    system_prompt = "\n\n".join(part for part in parts if part)
    return create_agent(
        state_schema=WordAgentState,
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
        middleware=build_agent_middleware(summary_model=llm, system_prompt=system_prompt, tools=tools),
        checkpointer=checkpointer,
    )


async def _stream_graph(
    app,
    *,
    graph_input,
    config: dict,
    model_name: str,
    stop_event: threading.Event,
    tool_context: dict,
    tool_log: list[dict],
) -> AsyncGenerator[tuple, None]:
    """在独立任务中运行图，保证并发会话的工具上下文和取消信号互相隔离。"""
    chat_id = tool_context["chat_id"]
    queue: asyncio.Queue = asyncio.Queue()
    if chat_id:
        callback.register_loop(chat_id, asyncio.get_running_loop())

    async def run_stream() -> None:
        try:
            callback.bind_tool_context(model_name=model_name, stop_event=stop_event, request_context=tool_context)
            set_current_tool_log(tool_log)
            if stop_event.is_set():
                return
            # 断流重试仅由模型中间件处理，避免重放整轮输入和已完成的写操作。
            response = app.astream(input=graph_input, stream_mode=["messages", "custom", "updates"], config=config)
            async with aclosing(response):
                async for item in response:
                    if stop_event.is_set() or callback.is_stop_requested(chat_id):
                        break
                    await queue.put(item)
        except Exception as exc:
            await queue.put(exc)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run_stream(), name=f"agent:{chat_id}")
    try:
        while not stop_event.is_set() or not queue.empty():
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, Exception):
                if _is_context_overflow_error(item):
                    raise ContextOverflowError("上下文仍超出模型限制，请新建会话或减少输入内容") from item
                raise item
            if isinstance(item, tuple):
                yield item
    finally:
        stop_event.set()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def process_writing_request_stream(
    message: str,
    document_range: list[dict] | None = None,
    document_meta: list[dict] | dict | None = None,
    model: str | None = None,
    provider: str | None = None,
    mode: str | None = None,
    chat_id: str | None = None,
    attached_files: list[dict] | None = None,
    session_id: str | None = None,
    checkpointer=None,
    resume_command=None,
    resume_tool_log: list[dict] | None = None,
) -> AsyncGenerator[str, None]:
    """运行一次写作或问答请求，先输出前端事件，再输出持久化所需的数据。"""
    mode = normalize_mode(mode)
    model_name = resolve_model(model or "auto", provider or "")
    logger.info("开始处理请求，模式：%s，模型：%s", "智能体" if mode == "agent" else "问答", model_name)
    llm = init_chat_model_with_reasoning(model_name, provider=provider or "")

    mcp_tools, _mcp_clients, failures = await load_mcp_tools()
    for failed in failures:
        server_name = str(failed.get("name") or "未命名服务器")
        error = str(failed.get("error") or "未知错误")
        if len(error) > 300:
            error = error[:300] + "..."
        yield encode_event({"type": "status", "content": f"⚠️ MCP 服务器 {server_name} 加载失败: {error}"})

    base_tools = get_base_tools_for_mode(mode)
    mcp_tools = resolve_mcp_tool_names(base_tools, mcp_tools)
    app = _build_agent(llm, mode=mode, base_tools=base_tools, mcp_tools=mcp_tools, checkpointer=checkpointer)
    stream = AgentStream(
        tool_log=list(resume_tool_log or []),
        show_thinking=getattr(llm, "_wence_reasoning_effort", "medium") != "none",
        mcp_tool_names={tool.name for tool in mcp_tools},
    )
    stop_event = threading.Event()
    if chat_id:
        callback.register_stop_event(chat_id, stop_event)
        if callback.is_stop_requested(chat_id):
            stop_event.set()

    try:
        documents = normalize_document_meta(document_meta)
        turn = await build_turn_input(
            message, mode=mode, document_range=document_range, documents=documents, attached_files=attached_files
        )
        # Checkpointer 自动恢复历史。回答追问时只提交恢复指令。
        messages = [turn.message]
        graph_input = (
            resume_command
            if resume_command is not None
            else {
                "messages": messages,
                "request_context": {
                    "document_range": document_range,
                    "document_meta": document_meta,
                    "model": model,
                    "provider": provider,
                    "mode": mode,
                },
            }
        )
        tool_context = {
            "chat_id": chat_id,
            "session_id": session_id,
            "document_meta": documents[0] if len(documents) == 1 else documents,
            "provider": provider or "",
            "document_range": document_range,
        }
        config: dict = {"configurable": {"thread_id": build_runtime_thread_id(session_id, chat_id)}}
        if _langsmith_enabled:
            config.update(
                run_name=f"agent:{model_name}",
                tags=["agent", model_name, mode],
                metadata={
                    "model": model_name,
                    "mode": mode,
                    "has_document_range": bool(document_range),
                    "has_document_meta": bool(documents),
                    "chat_id": chat_id or "",
                    "session_id": session_id or "",
                },
            )

        response = _stream_graph(
            app,
            graph_input=graph_input,
            config=config,
            model_name=model_name,
            stop_event=stop_event,
            tool_context=tool_context,
            tool_log=stream.tool_log,
        )
        async with aclosing(response):
            async for kind, chunk in response:
                for event in stream.feed(kind, chunk):
                    yield encode_event(event)
        for event in stream.finish():
            yield encode_event(event)
        if mode == "agent" and document_range and not stream.has_tool_result and not stream.waiting_for_user:
            yield encode_event({"type": "status", "content": "⚠️ 没有检测到调用工具，模型可能不支持"})
        yield "data: [DONE]\n\n"

        assistant_content = stream.assistant_content
        usage = stream.tokens.totals(messages, assistant_content)
        logger.info(
            "本次请求 Token 用量：输入 %s，输出 %s，缓存命中 %s",
            f"{usage['input_tokens']:,}",
            f"{usage['output_tokens']:,}",
            f"{usage['cached_tokens']:,}",
        )
        yield encode_event(usage, channel="__token_usage__")
        yield encode_event(
            {"user": turn.memory_user, "assistant": assistant_content}, channel="__memory_conversation__"
        )
        yield encode_event(build_tool_json(stream.tool_log), channel="__tool_json__")
    except ContextOverflowError:
        raise
    except Exception as exc:
        logger.exception("智能体执行失败：%s", exc)
        yield encode_event({"type": "error", "content": _friendly_agent_error_message(exc)})
        yield "data: [DONE]\n\n"
    finally:
        stop_event.set()
        if chat_id:
            callback.unregister_stop_event(chat_id, stop_event)
        for tool in base_tools:
            if isinstance(tool, PythonTool) and tool.is_running:
                await asyncio.to_thread(tool.close)
