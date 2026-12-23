"""子 Agent 的角色定义、只读工具权限和提示文件。"""

from pathlib import Path
from typing import Any

from app.services.utils import read_prompt

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


class BaseSubAgent:
    """各角色共享只读权限，文档写入由主 Agent 负责。"""

    agent_type: str
    config: dict[str, Any]
    fallback_prompt: str
    ALLOWED_TOOLS = ("list_document", "read_document", "search_document")

    @property
    def prompt_file(self) -> str:
        return f"agent-prompt-{self.agent_type}.md"

    def get_system_prompt(self, context: dict[str, Any] | None = None) -> str:
        try:
            return read_prompt(_PROMPTS_DIR / self.prompt_file) or self.fallback_prompt
        except (OSError, UnicodeError):
            return self.fallback_prompt

    def get_allowed_tools(self) -> list[str]:
        return list(self.ALLOWED_TOOLS)


class ExploreSubAgent(BaseSubAgent):
    """探索子智能体。专门用于快速定位文档内容和分析结构。"""

    agent_type: str = "explore"
    config: dict[str, Any] = {
        "name": "Explore",
        "description": "文档搜索和探索专家，快速定位内容并分析文档结构",
        "model": None,
        "max_turns": 10,
        "background": False,
    }
    fallback_prompt = "You are a document search specialist."


class PlanSubAgent(BaseSubAgent):
    """规划子智能体。用于分析需求并设计实现方案。"""

    agent_type: str = "plan"
    config: dict[str, Any] = {
        "name": "Plan",
        "description": "软件架构师和规划专家，设计实现方案并规划实施步骤",
        "model": None,
        "max_turns": 15,
        "background": False,
    }
    fallback_prompt = "You are a planning specialist."


class ReviewerSubAgent(BaseSubAgent):
    """评审子智能体。用于专业评审文档并提供可操作的反馈。"""

    agent_type: str = "reviewer"
    config: dict[str, Any] = {
        "name": "Reviewer",
        "description": "专业文档评审专家，提供具体的修改建议和可操作的反馈",
        "model": None,
        "max_turns": 15,
        "background": False,
    }
    fallback_prompt = "You are a professional document reviewer."


class GeneralPurposeSubAgent(BaseSubAgent):
    """通用子智能体。用于执行多步骤复杂任务。"""

    agent_type: str = "general-purpose"
    config: dict[str, Any] = {
        "name": "GeneralPurpose",
        "description": "通用目的智能体，执行多步骤复杂任务",
        "model": None,
        "max_turns": 25,
        "background": False,
    }
    fallback_prompt = "You are a general-purpose document assistant."


explore_agent = ExploreSubAgent()
plan_agent = PlanSubAgent()
reviewer_agent = ReviewerSubAgent()
general_purpose_agent = GeneralPurposeSubAgent()

SUB_AGENTS = {
    agent.agent_type: agent
    for agent in (
        explore_agent,
        plan_agent,
        reviewer_agent,
        general_purpose_agent,
    )
}
SUB_AGENT_PROMPT_FILES = {key: [agent.prompt_file] for key, agent in SUB_AGENTS.items()}
SUB_AGENT_TOOLS = {key: agent.get_allowed_tools() for key, agent in SUB_AGENTS.items()}


def get_sub_agent(agent_type: str) -> BaseSubAgent | None:
    return SUB_AGENTS.get(agent_type)


def get_all_sub_agent_types() -> list[str]:
    return list(SUB_AGENTS)


def get_sub_agent_info(agent_type: str) -> dict[str, Any]:
    agent = get_sub_agent(agent_type)
    return {
        "type": agent_type,
        "description": agent.config["description"] if agent else "未知类型",
        "tools": agent.get_allowed_tools() if agent else [],
    }


def list_available_sub_agents() -> list[dict[str, Any]]:
    return [get_sub_agent_info(key) for key in SUB_AGENTS]
