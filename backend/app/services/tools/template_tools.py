"""Capture a document template through the current Word or WPS add-in."""

from typing import Annotated
from uuid import uuid4

from langchain_core.tools import tool
from langgraph.config import get_stream_writer
from pydantic import Field

from app.services.templates import MAX_INSTRUCTIONS_LENGTH
from app.services.word_sections import SectionEdit

from .callback import _current_chat_id, is_stop_requested
from .document_tools import RequiredDocIdInput, _normalize_required_doc_id, _wait_for_frontend_mutation


@tool
def save_document_template(
    docId: RequiredDocIdInput,
    name: Annotated[str, Field(min_length=1, max_length=120)],
    instructions: Annotated[str, Field(min_length=1, max_length=MAX_INSTRUCTIONS_LENGTH)],
) -> dict:
    """Archive an open Word document as a reusable gallery template.

    Use after analyzing a reference with the word-template-summary Skill.
    docId must identify the reference document. Provide a short human-readable
    name and Markdown instructions covering document structure, formatting,
    fixed text, editable fields, and verification. The tool captures the original
    document file and the full DocxJSON from the add-in without editing the reference.
    """
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required"}
    request_id = str(uuid4())
    get_stream_writer()({
        "type": "save_document_template",
        "requestId": request_id,
        "docId": _normalize_required_doc_id(docId),
        "name": name,
        "instructions": instructions,
    })
    response = _wait_for_frontend_mutation(request_id, timeout=120)
    if not response or not response.get("success"):
        return {"success": False, "error": (response or {}).get("error") or "The add-in did not confirm the archive"}
    return {
        "success": True,
        "name": name,
        "id": request_id,
        "instructionsPath": f"template/{request_id}/instructions.md",
    }


@tool
def list_document_templates() -> list[dict]:
    """Find saved gallery templates by name before writing an article from one."""
    from app.services.templates import list_templates
    return [{"id": entry["id"], "name": entry["name"], "source": entry["originalName"]} for entry in list_templates()]


@tool
async def write_from_template(template_id: str, writing_request: str) -> dict:
    """Write a new DOCX from a saved gallery template. Include the user's subject, source facts and scope."""
    from uuid import UUID
    from app.core.config import settings
    from app.services.template_agent import write_article
    from .callback import _current_model_name, _current_request_context

    context = _current_request_context.get() or {}
    output = await write_article(UUID(template_id), writing_request, _current_model_name.get() or "auto",
                                 context.get("provider", ""))
    return {**output, "download": f"http://localhost:{settings.PORT}/api/templates/output/{output['id']}/file"}


def _live_layout_request(kind, doc_id, **payload):
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required"}
    request_id = str(uuid4())
    get_stream_writer()({"type": kind, "requestId": request_id,
                         "docId": _normalize_required_doc_id(doc_id), **payload})
    response = _wait_for_frontend_mutation(request_id, timeout=90)
    if not response or not response.get("success"):
        return {"success": False, "requiresRead": kind == "set_section_layout",
                "error": (response or {}).get("error") or "The editor did not confirm the operation"}
    return response["layoutResult"]


@tool
def read_section_layout(docId: RequiredDocIdInput) -> dict:
    """Read native section numbering, first/odd/even headers and footers, fields, links and text before editing."""
    return _live_layout_request("read_section_layout", docId)


@tool
def set_section_layout(docId: RequiredDocIdInput, settings: list[SectionEdit]) -> dict:
    """Set native headers, footers and numbering by section. Submit all desired changes in one call. Inspect read_section_layout first.
    Story text replaces its entire contents; omit text for alignment or links alone. Following
    linked sections inherit changes. WPS edits in place. Word opens a copy for advanced section
    settings unavailable in Office.js; report the returned destination to the user.
    """
    return _live_layout_request("set_section_layout", docId, settings=[s.model_dump(exclude_none=True) for s in settings])
