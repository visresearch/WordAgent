"""供 Agent 装配的文档工具。"""

from .layout import adjust_document, build_insert_break, read_section_layout, set_section_layout
from .manage import build_create_document, copy_document, summary_document
from .read import build_read_document, build_search_document, list_document, view_document
from .write import build_delete_document, build_edit_document, build_generate_document

__all__ = [
    "adjust_document",
    "build_create_document",
    "build_delete_document",
    "build_edit_document",
    "build_generate_document",
    "build_insert_break",
    "build_read_document",
    "build_search_document",
    "copy_document",
    "list_document",
    "read_section_layout",
    "set_section_layout",
    "summary_document",
    "view_document",
]
