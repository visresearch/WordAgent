"""Shared markdown for single-agent tool descriptions and usage snippets."""

from __future__ import annotations

from pathlib import Path

from app.services.utils import read_prompt

_PROMPTS_DIR = Path(__file__).resolve().parent


def read_tool_prompt(file_name: str) -> str:
    """Load a markdown file from this package directory."""
    return read_prompt(_PROMPTS_DIR / file_name)


_TOOL_DESCRIPTION_FILES: dict[str, str] = {
    "ask_user": "tool-description-ask-user.md",
    "list_document": "tool-description-list-document.md",
    "read_document": "tool-description-read-document.md",
    "view_document": "tool-description-view-document.md",
    "generate_document": "tool-description-generate-document.md",
    "delete_document": "tool-description-delete-document.md",
    "edit_document": "tool-description-edit-document.md",
    "insert_break": "tool-description-insert-break.md",
    "create_document": "tool-description-create-document.md",
    "copy_document": "tool-description-copy-document.md",
    "search_document": "tool-description-search-document.md",
    "load_skill_context": "tool-description-load-skill-context.md",
    "list_file": "tool-description-list-file.md",
    "read_file": "tool-description-read-file.md",
    "edit_file": "tool-description-edit-file.md",
    "run_sub_agent": "tool-description-run-subagent.md",
    "python_repl": "tool-description-python-repl.md",
}


def get_tool_description(tool_name: str) -> str:
    """Return tool schema description markdown for ``tool_name``."""
    file_name = _TOOL_DESCRIPTION_FILES.get(tool_name)
    if not file_name:
        raise KeyError(f"No description file mapped for tool: {tool_name}")
    return read_tool_prompt(file_name)


__all__ = ["read_tool_prompt", "get_tool_description", "_TOOL_DESCRIPTION_FILES"]
