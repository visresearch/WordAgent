"""主 Agent 与子 Agent 的运行、提示词和能力装配。"""

from typing import Literal


def normalize_mode(mode: str | None) -> Literal["agent", "ask"]:
    """路由、提示词和工具装配使用相同的模式默认值。"""
    return "ask" if (mode or "").strip().lower() == "ask" else "agent"
