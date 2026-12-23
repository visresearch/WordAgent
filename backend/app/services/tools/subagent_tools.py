"""可选子 Agent 工具。主 Agent 默认不注册，在真正调用时加载执行器。"""

from __future__ import annotations

import json
from typing import Literal

from langchain_core.tools import tool

from .callback import _current_request_context


def build_run_sub_agent(description: str):
    """根据传入的 description 构造 run_sub_agent 工具实例。"""

    @tool(description=description)
    def run_sub_agent(
        description: str,
        prompt: str,
        agent_type: Literal["reviewer", "explore", "plan", "general-purpose"] = "reviewer",
    ) -> str:
        """创建并运行子智能体来完成专项任务。

        可用的子智能体类型：
        - reviewer: 专业文档评审专家，提供修改建议
        - explore: 文档搜索和探索专家，快速定位内容
        - plan: 架构师和规划专家，设计实现方案
        - general-purpose: 通用目的智能体，执行复杂任务
        """
        # 延迟导入避免循环依赖
        from app.services.agent.subagents import run_sub_agent_task

        context = _current_request_context.get(None) or {}
        document_range = context.get("document_range") if isinstance(context, dict) else None

        context_lines: list[str] = []
        if isinstance(document_range, list) and document_range:
            context_lines.append("[Document Ranges]")
            context_lines.append(json.dumps(document_range, ensure_ascii=False))

        sub_prompt = prompt
        if context_lines:
            context_block = "\n".join(context_lines)
            sub_prompt = (
                f"{prompt}\n\nThe following context is injected by main agent runtime; "
                f"use it if relevant:\n{context_block}"
            )

        return run_sub_agent_task(
            description=description,
            prompt=sub_prompt,
            agent_type=agent_type,
        )

    return run_sub_agent


__all__ = ["build_run_sub_agent"]
