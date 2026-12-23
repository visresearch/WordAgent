"""创建文档、跨文档复制和存档模板。"""

from __future__ import annotations

from typing import Annotated

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import Field

from app.services.documents.context import (
    RequiredDocIdInput,
    RequiredParaIdInput,
    normalize_paragraph_location,
    normalize_required_doc_id,
)
from app.services.documents.templates import MAX_INSTRUCTIONS_LENGTH
from app.services.tools.callback import has_active_chat
from app.services.tools.prompts import get_tool_description
from app.services.utils.identifiers import parse_int_like

from .bridge import EditorRequest
from .history import summary_source


def _create_document_impl() -> str:
    """请求前端创建并打开一个新的空白 DOCX 文档。"""
    result = EditorRequest().send("create_document", format="docx", content="📄 正在创建新的空白 DOCX 文档")
    if not result:
        return "The editor has not confirmed the new blank DOCX. Verify the destination before writing."
    if result.get("success") is not True:
        return f"Failed to create a new blank DOCX document: {result.get('error') or 'unconfirmed'}"
    if result.get("requiresNewTaskPane"):
        return (
            "New blank DOCX opened in a separate Word window. This chat is attached to the original "
            "document. Continue from the new window's task pane before writing."
        )
    document_id = parse_int_like(result.get("documentId"))
    if document_id is None or document_id == 0:
        return "New blank DOCX opened without a stable target ID. Verify the destination before writing."
    return f"New blank DOCX document created and opened (documentId={document_id})"


def build_create_document(description: str):
    """根据传入的 description 构造 create_document 工具实例。"""

    @tool(description=description)
    def create_document() -> str:
        """Create and open a new blank DOCX document in the active Word/WPS application."""
        return _create_document_impl()

    return create_document


@tool(description=get_tool_description("copy_document"))
def copy_document(
    sourceDocID: RequiredDocIdInput,
    start_paraID: RequiredParaIdInput,
    end_paraID: RequiredParaIdInput,
    targetDocID: RequiredDocIdInput,
    insertID: RequiredParaIdInput,
) -> dict:
    source_id = normalize_required_doc_id(sourceDocID)
    target_id = normalize_required_doc_id(targetDocID)
    start_id = parse_int_like(start_paraID)
    end_id = parse_int_like(end_paraID)
    insert_id = parse_int_like(insertID)
    if not start_id or not end_id or insert_id is None:
        return {
            "success": False,
            "error": "Use source paragraph IDs for both endpoints and a target paragraph ID or 0 for insertID.",
        }
    if not has_active_chat():
        return {"success": False, "error": "An active Word or WPS chat is required to copy a document range."}

    request = EditorRequest()
    request.status("📄 正在复制文档段落")
    response = request.send(
        "copy_document",
        sourceDocID=source_id,
        start_paraID=start_id,
        end_paraID=end_id,
        targetDocID=target_id,
        insertID=insert_id,
        timeout=120,
    )
    if response is None:
        return {
            "success": None,
            "requiresRead": True,
            "error": "Insertion was not confirmed. Read the target before retrying.",
        }
    if not response.get("success"):
        return {
            "success": False,
            "error": response.get("error") or "The editor could not copy the requested range.",
            "requiresRead": bool(response.get("requiresRead")),
        }
    inserted_doc_id = parse_int_like(response.get("documentId"))
    if inserted_doc_id is None or (target_id != 0 and inserted_doc_id != target_id):
        return {
            "success": None,
            "requiresRead": True,
            "error": "The editor did not confirm the requested target document.",
        }
    return {
        "success": True,
        "targetDocID": inserted_doc_id,
        "documentName": response.get("documentName"),
        "insertID": insert_id,
        "lastParagraph": normalize_paragraph_location(response.get("lastParagraph")),
        "revisionCount": response.get("revisionCount", 0),
    }


@tool
def summary_document(
    name: Annotated[str, Field(min_length=1, max_length=120)],
    instructions: Annotated[str, Field(min_length=1, max_length=MAX_INSTRUCTIONS_LENGTH)],
    runtime: ToolRuntime,
) -> dict:
    """Save a reusable template from the source successfully inspected with read_document in this turn.
    Resolve its current docId with list_document before reading; a read from a previous
    user turn does not establish the current source identity.
    Follow word-template-summary. Supply the gallery name and complete Markdown writing
    instructions. The editor archives the inspected original, its layout, and assets.
    """
    doc_id = summary_source(runtime.state.get("messages", []))
    if doc_id is None:
        return {
            "success": False,
            "error": "No successful single-source read in this user turn; archive not started.",
            "recovery": (
                "Call list_document now, identify the intended open source, then read a representative range "
                "with its current docId in a separate read_document call. After that succeeds, retry "
                "summary_document with the already prepared instructions."
            ),
        }
    if not has_active_chat():
        return {"success": False, "error": "An active Word or WPS chat is required"}
    request = EditorRequest()
    response = request.send("summary_document", docId=doc_id, name=name, instructions=instructions, timeout=120)
    if not response or not response.get("success"):
        return {"success": False, "error": (response or {}).get("error") or "The editor did not confirm the archive"}
    return {"success": True, "id": request.id, "instructionsPath": f"template/{request.id}/instructions.md"}
