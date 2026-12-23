"""在独立的内存检查点上运行只读子 Agent。"""

import time
import uuid
from typing import Any, Literal

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer

from app.core.logging import get_logger
from app.services.agent.middleware import build_agent_middleware
from app.services.agent.tools import TOOL_MAP
from app.services.llm.client import init_chat_model_with_reasoning, resolve_model
from app.services.tools.callback import _current_chat_id, _current_model_name, is_stop_requested
from app.services.utils.messages import extract_latest_final_ai_text

from .registry import SUB_AGENTS, get_sub_agent

logger = get_logger(__name__)


def resolve_sub_agent_tools(agent_type: str) -> tuple[list, dict[str, Any]]:
    """仅解析角色声明的工具。"""
    agent = get_sub_agent(agent_type)
    tools = [TOOL_MAP[name] for name in agent.get_allowed_tools()] if agent else []
    return tools, {tool.name: tool for tool in tools}


def build_sub_agent_system_prompt(agent_type: str) -> str:
    agent = get_sub_agent(agent_type)
    return agent.get_system_prompt() if agent else "You are a document assistant."


def run_sub_agent_task(
    description: str,
    prompt: str,
    agent_type: Literal["reviewer", "explore", "plan", "general-purpose"] = "reviewer",
    model: str | None = None,
    max_turns: int | None = None,
) -> str:
    """运行子智能体并返回结果。"""
    writer = get_stream_writer()

    if agent_type not in SUB_AGENTS:
        available = ", ".join(SUB_AGENTS)
        return f"Error: Unknown sub-agent type '{agent_type}'. Available: {available}"

    emojis = {"reviewer": "🔍", "explore": "🗺️", "plan": "📋", "general-purpose": "🤖"}
    writer({"type": "status", "content": f"{emojis.get(agent_type, '🤖')} 启动 {agent_type}: {description}"})
    logger.info("启动子智能体：%s", agent_type)

    tools, _ = resolve_sub_agent_tools(agent_type)

    parent_model = _current_model_name.get(None) or resolve_model("auto")
    use_model = model or parent_model
    llm = init_chat_model_with_reasoning(use_model)

    system_prompt = build_sub_agent_system_prompt(agent_type)

    app = create_agent(
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
        middleware=build_agent_middleware(summary_model=llm),
        checkpointer=InMemorySaver(),
    )

    messages = [HumanMessage(content=prompt)]

    final_text = ""
    tool_call_count = 0
    start_time = time.time()

    try:
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        for stream_item in app.stream(input={"messages": messages}, stream_mode=["values", "custom"], config=config):
            chat_id = _current_chat_id.get(None)
            if is_stop_requested(chat_id):
                logger.debug("[SubAgent] ⛔ 停止信号")
                break

            if not isinstance(stream_item, tuple):
                continue

            input_type, chunk = stream_item

            if input_type == "custom" and isinstance(chunk, dict):
                writer(chunk)

            elif input_type == "values":
                current_messages = chunk.get("messages", [])

                # values 是完整状态，同一条工具返回会出现在多个快照里。
                tool_call_count = sum(isinstance(msg, ToolMessage) for msg in current_messages)
                final_text = extract_latest_final_ai_text(current_messages) or final_text

        duration = time.time() - start_time
        writer(
            {"type": "status", "content": f"✅ {agent_type} 完成，耗时 {duration:.1f}s，工具调用 {tool_call_count} 次"}
        )
        logger.info("子智能体 %s 执行结束，耗时 %.1f 秒", agent_type, duration)

    except Exception as e:
        logger.exception("子智能体执行失败：%s", e)
        return f"Sub-agent failed: {e}"

    if final_text:
        return final_text
    if tool_call_count > 0:
        return f"{agent_type} completed, executed {tool_call_count} tool calls."
    return "Sub-agent returned no results"


# ---------------------------------------------------------------------------
# 便捷函数
# ---------------------------------------------------------------------------


def run_explore_agent(description: str, prompt: str, **kwargs) -> str:
    return run_sub_agent_task(description, prompt, "explore", **kwargs)


def run_plan_agent(description: str, prompt: str, **kwargs) -> str:
    return run_sub_agent_task(description, prompt, "plan", **kwargs)


def run_reviewer_agent(description: str, prompt: str, **kwargs) -> str:
    return run_sub_agent_task(description, prompt, "reviewer", **kwargs)


def run_general_purpose_agent(description: str, prompt: str, **kwargs) -> str:
    return run_sub_agent_task(description, prompt, "general-purpose", **kwargs)
