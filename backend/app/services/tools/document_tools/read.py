"""列出打开的文档、读取选区、搜索和查看页面。"""

from __future__ import annotations

import json
from typing import Annotated
from uuid import UUID

from langchain_core.tools import tool
from langgraph.config import get_stream_writer
from pydantic import Field

from app.core.logging import get_logger
from app.services.documents.content import compact_doc_json
from app.services.documents.context import (
    ParaIdInput,
    RequiredDocIdInput,
    normalize_document_meta,
    normalize_required_doc_id,
)
from app.services.documents.view import MAX_VIEW_PAGES, RENDER_DPI, ViewMode, view_images
from app.services.tools.callback import has_active_chat, wait_for_search_response
from app.services.tools.prompts import get_tool_description
from app.services.tools.schemas import DocumentQuery
from app.services.utils.identifiers import parse_int_like

from .bridge import EditorRequest

logger = get_logger(__name__)


@tool(description=get_tool_description("list_document"))
def list_document() -> dict:
    request = EditorRequest()
    result = request.send("list_document", content="📋 正在获取打开的文档列表")

    def fail(error: str) -> dict:
        request.emit("list_document_complete", success=False, content=f"⚠️ 文档列表获取失败：{error}")
        return {"success": False, "error": error}

    if not result or result.get("error") or result.get("success") is False:
        return fail((result or {}).get("error") or "编辑器未确认文档列表")
    documents = result.get("documents")
    if not isinstance(documents, list):
        return fail("编辑器返回了无效的文档列表")
    documents = normalize_document_meta(documents)
    active_id = parse_int_like(result.get("activeDocumentId"))
    request.emit(
        "list_document_complete",
        success=True,
        count=len(documents),
        content=f"✅ 文档列表获取完成（共 {len(documents)} 篇文档）",
    )
    return {"success": True, "count": len(documents), "activeDocumentId": active_id, "documents": documents}


def _read_document_impl(
    startParaIndex: int | None,
    endParaIndex: int | None,
    startParaID: ParaIdInput,
    endParaID: ParaIdInput,
    docId: RequiredDocIdInput,
    mode: str = "full",
) -> tuple[str, dict | None]:
    """read_document 的核心逻辑，被工厂函数包裹后变成 LangChain @tool。"""
    resolved_doc_id = normalize_required_doc_id(docId)
    read_mode = "lightweight" if mode == "lightweight" else "full"
    startParaID = parse_int_like(startParaID)
    endParaID = parse_int_like(endParaID)
    use_para_id_mode = startParaID is not None
    if use_para_id_mode and endParaID is None:
        endParaID = startParaID
    if not use_para_id_mode:
        if startParaIndex is None:
            startParaIndex = 0
        if endParaIndex is None:
            endParaIndex = startParaIndex

    if use_para_id_mode:
        range_desc = f"段落ID {startParaID} - {endParaID}"
    else:
        range_desc = f"段落索引 {startParaIndex} - {endParaIndex}"

    request = EditorRequest()
    result = request.send(
        "read_document",
        content=f"📑 正在读取文档（{range_desc}）",
        startParaIndex=startParaIndex,
        endParaIndex=endParaIndex,
        startParaID=startParaID,
        endParaID=endParaID,
        docId=resolved_doc_id,
        mode=read_mode,
    )

    def read_failed(error: str) -> tuple[str, None]:
        request.emit("read_complete", docId=resolved_doc_id, success=False, content=f"⚠️ 读取文档失败: {error}")
        return (
            json.dumps(
                {
                    "success": False,
                    "docId": resolved_doc_id,
                    "error": error,
                    "recovery": (
                        "Call list_document to verify the intended document's current ID before retrying. "
                        "If it is still open, use its current docId and verify the requested range."
                    ),
                },
                ensure_ascii=False,
            ),
            None,
        )

    if not result or result.get("error") or result.get("success") is False:
        return read_failed((result or {}).get("error") or "编辑器未确认读取结果")
    document = result.get("documentJson")
    if not isinstance(document, dict) or not (
        isinstance(document.get("paragraphs"), list) or isinstance(document.get("tables"), list)
    ):
        return read_failed("编辑器未返回有效的文档内容")
    # Document identity is internal evidence for follow-up tools, not body content.
    legacy_meta = document.get("meta")
    actual_id = parse_int_like(result.get("documentId"))
    if actual_id is None and isinstance(legacy_meta, dict):
        actual_id = parse_int_like(legacy_meta.get("documentId"))
    if actual_id is not None and resolved_doc_id not in (0, actual_id):
        return read_failed("编辑器返回了不同的文档")
    try:
        content = compact_doc_json(document)
    except (AttributeError, TypeError, ValueError) as exc:
        return read_failed(f"无法解析编辑器返回的文档内容：{exc}")
    request.emit("read_complete", docId=resolved_doc_id, success=True, content=f"📑 文档读取完成（{range_desc}）")
    return content, {"documentId": actual_id} if actual_id is not None else None


def build_read_document(description: str):
    """根据传入的 description 构造 read_document 工具实例。"""

    @tool(description=description, response_format="content_and_artifact")
    def read_document(
        docId: RequiredDocIdInput,
        startParaIndex: int | None = None,
        endParaIndex: int | None = None,
        startParaID: ParaIdInput = None,
        endParaID: ParaIdInput = None,
        mode: str = "full",
    ) -> tuple[str, dict | None]:
        """Read document content. Requests the frontend to parse and return the specified paragraph range via WebSocket.

        Args:
            startParaIndex: Starting paragraph index (0-based), used in index mode.
            endParaIndex: Ending paragraph index (inclusive), used in index mode.
            startParaID: Starting paragraph ID (int-like, supports signed numeric strings), used in paraID mode.
            endParaID: Ending paragraph ID (int-like), used in paraID mode. Defaults to startParaID.
            docId: Required document ID (int-like). Positive/negative are both allowed. 0 means current active document.
            mode: Read mode. "lightweight" reads paragraph text and IDs only. "full" reads text, styles, tables, images, and client-provided paragraph page ranges.
        """
        return _read_document_impl(startParaIndex, endParaIndex, startParaID, endParaID, docId, mode)

    return read_document


def _search_result(response: dict, query: dict) -> dict:
    """按匹配顺序建议最多 20 个不重复的阅读范围，优先使用段落 ID。"""
    count = response.get("matchCount", 0)
    if count <= 0:
        return {
            "matches": [],
            "matchCount": 0,
            "matchedParaIndices": [],
            "matchedParaIDs": [],
            "suggestedReadRanges": [],
            "triedQuery": query,
            "retryAdvice": "Try alternative keywords (synonyms, abbreviations, section names, core terms).",
        }
    matches = response.get("matches", [])
    indices = set()
    ids = set()
    ranges = []
    seen = set()
    for match in matches:
        if not isinstance(match, dict):
            continue
        index = match.get("paragraphIndex")
        paragraph_id = match.get("paragraphId")
        if isinstance(index, int):
            indices.add(index)
        if isinstance(paragraph_id, int):
            ids.add(paragraph_id)
            field, value = "ParaID", paragraph_id
        elif isinstance(index, int):
            field, value = "ParaIndex", index
        else:
            continue
        if len(ranges) < 20 and (field, value) not in seen:
            seen.add((field, value))
            ranges.append({f"start{field}": value, f"end{field}": value})
    if isinstance(response.get("matchedParaIDs"), list):
        ids.update(pid for pid in response["matchedParaIDs"] if isinstance(pid, int))
    return {
        "matches": matches,
        "matchCount": count,
        "matchedParaIndices": sorted(indices),
        "matchedParaIDs": sorted(ids),
        "suggestedReadRanges": ranges,
        "coverageAdvice": "When multiple candidates are found, read nearby context around each candidate in paragraph-index order, and stop early once evidence is sufficient.",
    }


def _search_document_impl(query: DocumentQuery, docId: RequiredDocIdInput) -> str:
    """搜索仍通过旧版查询队列回传结果。"""
    doc_id = normalize_required_doc_id(docId)
    query_dict = query.model_dump(exclude_none=True)
    filter_desc = ", ".join(f"{k}={v}" for k, v in query_dict.get("filters", {}).items())
    writer = get_stream_writer()
    if writer:
        writer(
            {
                "type": "search_document",
                "content": f"🔍 正在搜索文档: {filter_desc}",
                "query": query_dict,
                "docId": doc_id,
            }
        )

    def failed(reason: str) -> str:
        return json.dumps({"matches": [], "matchCount": 0, "error": reason}, ensure_ascii=False)

    try:
        response = wait_for_search_response()
        if response is None:
            return failed("non-websocket")
        if response.get("type") == "stop" or response.get("error") == "stopped_by_user":
            return failed("stopped_by_user")
        result = _search_result(response, query_dict)
        count = result["matchCount"]
        if writer:
            content = f"✅ 搜索完成，找到 {count} 处匹配" if count else "⚠️ 未找到匹配内容，建议更换关键词重试"
            writer({"type": "query_complete", "content": content, "docId": doc_id})
        return json.dumps(result, ensure_ascii=False)
    except TimeoutError:
        if writer:
            writer({"type": "status", "content": "⏰ 搜索超时", "docId": doc_id})
        return failed("timeout")
    except Exception as exc:
        logger.error("等待查询结果出错: %s", exc)
        return failed(str(exc))


def build_search_document(description: str):
    """构造按文字或样式查询文档的工具。"""

    @tool(description=description)
    def search_document(query: DocumentQuery, docId: RequiredDocIdInput) -> str:
        """Search document content. Requests the frontend to search for matching content by text or style criteria.

        Args:
            query: The search query with filters.
            docId: Required document ID (int-like). Positive/negative are both allowed. 0 means current active document.
        """
        return _search_document_impl(query, docId)

    return search_document


@tool(description=get_tool_description("view_document"), response_format="content_and_artifact")
def view_document(
    page_start: Annotated[int, Field(ge=1, description="First physical page number (1-based, inclusive)")],
    page_end: Annotated[int, Field(ge=1, description="Last physical page number (1-based, inclusive)")],
    mode: Annotated[
        ViewMode, Field(description="single produces one PNG per page, combine stacks pages top to bottom")
    ],
    docId: Annotated[
        RequiredDocIdInput, Field(description="Document ID; 0 means the current document at render time")
    ] = 0,
) -> tuple[str, dict | None]:
    if page_end < page_start:
        return "The last page must be greater than or equal to the first page.", None
    if page_end - page_start + 1 > MAX_VIEW_PAGES:
        return (
            f"View at most {MAX_VIEW_PAGES} pages per call to avoid overwhelming the vision model. "
            "Choose the most representative pages; use read_document and read_section_layout for other pages. "
            "Do not launch multiple view_document calls in parallel.",
            None,
        )
    if not has_active_chat():
        return "An active Word or WPS chat is required to view document pages.", None

    doc_id = normalize_required_doc_id(docId)
    request = EditorRequest()
    request.status(f"🖼️ 正在检查渲染文档第 {page_start}–{page_end} 页")
    response = request.send(
        "view_document", docId=doc_id, page_start=page_start, page_end=page_end, mode=mode, timeout=120
    )
    if not response or not response.get("success"):
        detail = (response or {}).get("error") or "The add-in did not confirm the render."
        return f"Unable to view document: {detail}", None

    rendered_id = parse_int_like(response.get("documentId"))
    if rendered_id is None or (doc_id != 0 and rendered_id != doc_id):
        return "The editor did not confirm the requested document as the render source.", None
    images = view_images(UUID(request.id), page_start, page_end, mode)
    if not all(path.is_file() for _, path in images):
        return "The rendered page images are missing from the temporary directory.", None
    name = response.get("documentName") or "(unnamed)"
    result = [
        f"Rendered {name} (documentId={rendered_id}), pages {page_start}–{page_end}, at "
        f"{RENDER_DPI} DPI ({mode}). Saved PNG files:"
    ]
    result.extend(f"- {label}: {path.as_posix()}" for label, path in images)
    return "\n".join(result), {"images": [(label, path.as_posix()) for label, path in images]}
