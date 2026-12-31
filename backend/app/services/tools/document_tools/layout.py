"""分页与分节、页边距及原生页眉页脚工具。"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import tool

from app.services.documents.context import (
    RequiredDocIdInput,
    RequiredParaIdInput,
    normalize_paragraph_location,
    normalize_required_doc_id,
)
from app.services.documents.sections import SectionEdit
from app.services.tools.callback import has_active_chat
from app.services.tools.schemas import PageMarginsCm
from app.services.utils.identifiers import parse_int_like

from .bridge import EditorRequest

BreakType = Literal["wdLineBreak", "wdPageBreak", "wdSectionBreakNextPage"]
_BREAK_TYPES = {
    "wdLineBreak": "仅换行（Shift+Enter）",
    "wdPageBreak": "分页，下一页继续且保持页面设置",
    "wdSectionBreakNextPage": "下一页分节，可独立设置页眉、页脚、页码和纸张方向",
}


def _insert_break_impl(paraID: RequiredParaIdInput, breakType: BreakType | str, docId: RequiredDocIdInput = 0) -> dict:
    """在指定段落后插入换行、分页或下一页分节符。"""
    normalized_para_id = parse_int_like(paraID)
    if normalized_para_id is None:
        raise ValueError("insert_break requires a valid integer paraID")

    normalized_break_type = str(breakType or "").strip()
    if normalized_break_type not in _BREAK_TYPES:
        allowed = ", ".join(_BREAK_TYPES)
        raise ValueError(f"insert_break breakType must be one of: {allowed}")

    request = EditorRequest()
    response = request.send(
        "insert_break",
        docId=normalize_required_doc_id(docId),
        paraID=normalized_para_id,
        breakType=normalized_break_type,
        content=f"↩️ 已在段落 {normalized_para_id} 后插入{_BREAK_TYPES[normalized_break_type]}",
    )
    paragraph_after_break = normalize_paragraph_location((response or {}).get("paragraphAfterBreak"))
    result = request.mutation_result(
        response,
        breakType=normalized_break_type,
        sourceParaID=normalized_para_id,
        paragraphAfterBreak=paragraph_after_break,
        warning=(
            "Frontend response timed out or is unavailable. Do not repeat insert_break because the break may already exist; "
            "use read_document to locate the paragraph after the break."
        ),
    )
    if paragraph_after_break and not result.get("error"):
        if paragraph_after_break.get("pageStart") is not None:
            result["newPage"] = paragraph_after_break["pageStart"]
        result["meaning"] = (
            "paragraphAfterBreak identifies the paragraph immediately after the inserted break. "
            "Use paragraphAfterBreak.paraID as the insertion anchor for content that must continue after the break."
        )
    return result


def build_insert_break(description: str):
    """根据传入的 description 构造 insert_break 工具实例。"""

    @tool(description=description)
    def insert_break(paraID: RequiredParaIdInput, breakType: BreakType, docId: RequiredDocIdInput = 0) -> dict:
        """Insert a line, page, or next-page section break after a paragraph."""
        return _insert_break_impl(paraID, breakType, docId)

    return insert_break


@tool(
    description=(
        "Set page margins in centimeters on all sections of the target document. "
        "Pass docId and pageMarginsCm with at least one of top, bottom, left, right. "
        "Omitted sides keep their values in each section. Use docId=0 for the current document. "
        "Use list_document to check the current pageMarginsCm."
    )
)
def adjust_document(docId: RequiredDocIdInput, pageMarginsCm: PageMarginsCm) -> dict:
    doc_id = normalize_required_doc_id(docId)
    if not has_active_chat():
        return {"success": False, "error": "An active Word or WPS chat is required to adjust page margins."}

    result = EditorRequest().send(
        "adjust_document",
        content="📐 正在调整页边距",
        docId=doc_id,
        pageMarginsCm=pageMarginsCm.model_dump(exclude_none=True),
    )
    if result is None:
        return {
            "success": None,
            "requiresRead": True,
            "error": "Page margin update was not confirmed. Use list_document to check the actual margins.",
        }
    if result.get("type") == "stop" or result.get("error") == "stopped_by_user":
        return {"success": False, "error": "stopped_by_user"}
    return {key: result[key] for key in ("success", "docId", "pageMarginsCm", "error", "requiresRead") if key in result}


def _live_layout_request(kind: str, doc_id: RequiredDocIdInput, **payload) -> dict:
    if not has_active_chat():
        return {"success": False, "error": "An active Word or WPS chat is required"}
    response = EditorRequest().send(kind, docId=normalize_required_doc_id(doc_id), timeout=90, **payload)
    if not response or not response.get("success"):
        return {
            "success": False,
            "requiresRead": kind == "set_section_layout",
            "error": (response or {}).get("error") or "The editor did not confirm the operation",
        }
    return response["layoutResult"]


@tool
def read_section_layout(docId: RequiredDocIdInput) -> dict:
    """Read native section headers, footers, fields, numbering and links before editing.
    A null value means the editor cannot report it.
    """
    return _live_layout_request("read_section_layout", docId)


@tool
def set_section_layout(docId: RequiredDocIdInput, settings: list[SectionEdit]) -> dict:
    """Set native headers, footers and numbering by section. Submit all desired changes in one call. Inspect read_section_layout first.
    Story text replaces its entire contents; omit text for alignment or links alone. Following
    linked sections inherit changes. WPS edits in place and supports links, page formats and numbering restarts.
    Word only edits first-section stories and opens a copy for fields when supported.
    Report the destination and ask the user to save any new copy.
    """
    return _live_layout_request(
        "set_section_layout", docId, settings=[s.model_dump(exclude_none=True) for s in settings]
    )
