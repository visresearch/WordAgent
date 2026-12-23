"""装配主 Agent 的内置工具，按模式和请求隔离工具实例。"""

from app.services.agent import normalize_mode
from app.services.tools.ask_user import build_ask_user
from app.services.tools.document_tools import (
    adjust_document,
    build_create_document,
    build_delete_document,
    build_edit_document,
    build_generate_document,
    build_insert_break,
    build_read_document,
    build_search_document,
    copy_document,
    list_document,
    read_section_layout,
    set_section_layout,
    summary_document,
    view_document,
)
from app.services.tools.file_tools import build_edit_file, build_list_file, build_read_file
from app.services.tools.prompts import get_tool_description
from app.services.tools.python_tools import build_python_repl
from app.services.tools.skill_tools import build_load_skill_context

ask_user = build_ask_user(get_tool_description("ask_user"))
read_document = build_read_document(get_tool_description("read_document"))
generate_document = build_generate_document(get_tool_description("generate_document"))
search_document = build_search_document(get_tool_description("search_document"))
delete_document = build_delete_document(get_tool_description("delete_document"))
edit_document = build_edit_document(get_tool_description("edit_document"))
create_document = build_create_document(get_tool_description("create_document"))
insert_break = build_insert_break(get_tool_description("insert_break"))
load_skill_context = build_load_skill_context(get_tool_description("load_skill_context"))
python_repl = build_python_repl(get_tool_description("python_repl"))
list_file = build_list_file(get_tool_description("list_file"))
read_file = build_read_file(get_tool_description("read_file"))
edit_file = build_edit_file(get_tool_description("edit_file"))

# 两种模式共享文档读取与文件工具。顺序也决定了发送给模型的工具定义顺序。
_SHARED_TOOLS = [
    ask_user,
    load_skill_context,
    summary_document,
    list_document,
    read_document,
    view_document,
    read_section_layout,
    search_document,
]
_FILE_TOOLS = [list_file, read_file, edit_file]
ASK_BASE_TOOLS = [*_SHARED_TOOLS, *_FILE_TOOLS]
AGENT_BASE_TOOLS = [
    *_SHARED_TOOLS,
    generate_document,
    delete_document,
    edit_document,
    adjust_document,
    set_section_layout,
    create_document,
    copy_document,
    insert_break,
    python_repl,
    *_FILE_TOOLS,
]
TOOL_MAP = {tool.name: tool for tool in AGENT_BASE_TOOLS}


def get_base_tools_for_mode(mode: str | None) -> list:
    """无状态工具可共享，Python 执行命名空间必须按请求隔离。"""
    if normalize_mode(mode) == "ask":
        return list(ASK_BASE_TOOLS)
    return [
        build_python_repl(get_tool_description("python_repl")) if tool is python_repl else tool
        for tool in AGENT_BASE_TOOLS
    ]


def resolve_mcp_tool_names(base_tools: list, mcp_tools: list) -> list:
    """MCP 名称冲突时，保留内置工具名和加载器返回的原始实例。"""
    used_names = {tool.name for tool in base_tools}
    resolved = []
    for tool in mcp_tools:
        name = tool.name
        while name in used_names:
            name = f"mcp_{name}"
        resolved.append(tool if name == tool.name else tool.model_copy(update={"name": name}))
        used_names.add(name)
    return resolved
