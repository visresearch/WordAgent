"""单智能体工具入口。

这是 agent 模式所有工具的**唯一**对外暴露点。所有工具实现都放在共享层
`app.services.tools`，本文件只负责：
1. 用本模式自己的 prompt description 装配出工具实例；
2. 按模式拼装暴露给上层的工具集合 (AGENT_BASE_TOOLS / ASK_BASE_TOOLS)。

外部调用方仍然写 `from app.services.agent.tools import ...`，无需改动。
"""

from __future__ import annotations

from app.services.tools import (
    # schemas
    DocumentOutput,
    DocumentQuery,
    # callback
    _current_chat_id,
    _current_model_name,
    _current_request_context,
    _pending_loops,
    _pending_tool_requests,
    _stop_requested_sessions,
    adjust_document,
    build_ask_user,
    build_create_document,
    build_delete_document,
    build_edit_document,
    build_edit_file,
    build_generate_document,
    build_insert_break,
    build_list_file,
    build_load_skill_context,
    build_mcp_tools_prompt,
    build_python_repl,
    build_read_document,
    build_read_file,
    # build_run_sub_agent,  # 单智能体模式暂时停用子智能体工具。
    build_search_document,
    cleanup_tool_request,
    clear_stop,
    copy_document,
    create_tool_request,
    is_stop_requested,
    # MCP
    load_mcp_tools,
    register_loop,
    register_stop_event,
    unregister_stop_event,
    request_stop,
    submit_tool_response,
    view_document,
    wait_for_tool_response,
)
from app.services.tools.prompts import get_tool_description
from app.services.tools.template_tools import (
    list_document_templates, read_section_layout, save_document_template, set_section_layout, write_from_template,
)

# ---------------------------------------------------------------------------
# 用本模式的 prompt 装配出工具实例
# ---------------------------------------------------------------------------

ask_user = build_ask_user(get_tool_description("ask_user"))
read_document = build_read_document(get_tool_description("read_document"))
generate_document = build_generate_document(get_tool_description("generate_document"))
search_document = build_search_document(get_tool_description("search_document"))
delete_document = build_delete_document(get_tool_description("delete_document"))
edit_document = build_edit_document(get_tool_description("edit_document"))
create_document = build_create_document(get_tool_description("create_document"))
insert_break = build_insert_break(get_tool_description("insert_break"))
load_skill_context = build_load_skill_context(get_tool_description("load_skill_context"))
# 单智能体模式暂时停用子智能体工具注册；保留实现，后续可直接恢复。
# run_sub_agent = build_run_sub_agent(get_tool_description("run_sub_agent"))
python_repl = build_python_repl(get_tool_description("python_repl"))
list_file = build_list_file(get_tool_description("list_file"))
read_file = build_read_file(get_tool_description("read_file"))
edit_file = build_edit_file(get_tool_description("edit_file"))


# ---------------------------------------------------------------------------
# 工具集合
# ---------------------------------------------------------------------------

# 基础工具集（不含 MCP 动态工具）
AGENT_BASE_TOOLS = [
    ask_user,
    load_skill_context,
    save_document_template,
    list_document_templates,
    write_from_template,
    read_document,
    view_document,
    read_section_layout,
    search_document,
    generate_document,
    delete_document,
    edit_document,
    adjust_document,
    set_section_layout,
    create_document,
    copy_document,
    insert_break,
    python_repl,
    list_file,
    read_file,
    edit_file,
    # run_sub_agent,  # 单智能体模式暂时停用。
]
ASK_BASE_TOOLS = [
    ask_user,
    load_skill_context,
    save_document_template,
    read_document,
    view_document,
    read_section_layout,
    search_document,
    list_file,
    read_file,
    edit_file,
]


def get_base_tools_for_mode(mode: str | None) -> list:
    """无状态工具可共享；Python 执行命名空间必须按请求隔离。"""
    normalized = (mode or "agent").strip().lower()
    if normalized == "ask":
        return list(ASK_BASE_TOOLS)
    return [
        build_python_repl(get_tool_description("python_repl")) if tool is python_repl else tool
        for tool in AGENT_BASE_TOOLS
    ]


# 兼容旧引用
BASE_TOOLS = AGENT_BASE_TOOLS
ALL_TOOLS = BASE_TOOLS
TOOL_MAP = {t.name: t for t in BASE_TOOLS}


__all__ = [
    "ask_user",
    # tools
    "delete_document",
    "edit_document",
    "create_document",
    "copy_document",
    "insert_break",
    "adjust_document",
    "edit_file",
    "generate_document",
    "list_file",
    "load_skill_context",
    "save_document_template",
    "python_repl",
    "read_file",
    "read_document",
    "view_document",
    # "run_sub_agent",  # 单智能体模式暂时停用。
    "search_document",
    # tool sets
    "AGENT_BASE_TOOLS",
    "ASK_BASE_TOOLS",
    "BASE_TOOLS",
    "ALL_TOOLS",
    "TOOL_MAP",
    "get_base_tools_for_mode",
    # callback (re-export)
    "_current_chat_id",
    "_current_model_name",
    "_current_request_context",
    "_pending_loops",
    "_pending_tool_requests",
    "_stop_requested_sessions",
    "cleanup_tool_request",
    "clear_stop",
    "create_tool_request",
    "is_stop_requested",
    "register_loop",
    "register_stop_event",
    "unregister_stop_event",
    "request_stop",
    "submit_tool_response",
    "wait_for_tool_response",
    # schemas (re-export)
    "DocumentOutput",
    "DocumentQuery",
    # MCP (re-export)
    "load_mcp_tools",
    "build_mcp_tools_prompt",
]
