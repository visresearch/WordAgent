"""子 Agent 的注册信息与执行入口。"""

from .registry import (
    SUB_AGENT_PROMPT_FILES,
    SUB_AGENT_TOOLS,
    SUB_AGENTS,
    ExploreSubAgent,
    GeneralPurposeSubAgent,
    PlanSubAgent,
    ReviewerSubAgent,
    explore_agent,
    general_purpose_agent,
    get_all_sub_agent_types,
    get_sub_agent,
    get_sub_agent_info,
    list_available_sub_agents,
    plan_agent,
    reviewer_agent,
)
from .runner import (
    build_sub_agent_system_prompt,
    resolve_sub_agent_tools,
    run_explore_agent,
    run_general_purpose_agent,
    run_plan_agent,
    run_reviewer_agent,
    run_sub_agent_task,
)

__all__ = [
    # 子智能体定义
    "ExploreSubAgent",
    "PlanSubAgent",
    "ReviewerSubAgent",
    "GeneralPurposeSubAgent",
    "explore_agent",
    "plan_agent",
    "reviewer_agent",
    "general_purpose_agent",
    "SUB_AGENTS",
    "get_sub_agent",
    "get_all_sub_agent_types",
    # 运行函数
    "SUB_AGENT_PROMPT_FILES",
    "SUB_AGENT_TOOLS",
    "build_sub_agent_system_prompt",
    "get_sub_agent_info",
    "list_available_sub_agents",
    "resolve_sub_agent_tools",
    "run_explore_agent",
    "run_general_purpose_agent",
    "run_plan_agent",
    "run_reviewer_agent",
    "run_sub_agent_task",
]
