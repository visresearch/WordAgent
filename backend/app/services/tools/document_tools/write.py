"""生成、替换和删除文档内容。"""

from __future__ import annotations

from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from app.services.documents.content import count_generated_blocks
from app.services.documents.context import (
    DocIdInput,
    ParaIdInput,
    RequiredParaIdInput,
    normalize_doc_id,
    normalize_paragraph_location,
)
from app.services.documents.image_runs import ensure_image_payload_shape
from app.services.tools.schemas import DocumentOutput, GenerationInsertScope, Run
from app.services.utils.identifiers import parse_int_like

from .bridge import EditorRequest
from .history import document_character_styles


def _format_generated_document_message(
    para_count: int,
    table_count: int,
    image_count: int,
) -> str:
    """Build a generation summary without displaying zero-value item types."""
    generated_counts = []
    if para_count > 0:
        generated_counts.append(f"{para_count} 个段落")
    if table_count > 0:
        generated_counts.append(f"{table_count} 个表格")
    if image_count > 0:
        generated_counts.append(f"{image_count} 张图片")

    message = "📝 文档已生成"
    if generated_counts:
        message += f"，共 {'，'.join(generated_counts)}"
    return message


def _generate_document_impl(
    document: DocumentOutput,
    docId: DocIdInput,
    insertParaID: RequiredParaIdInput,
    insertScope: GenerationInsertScope = "after_paragraph",
) -> dict:
    """generate_document 的核心逻辑。"""
    resolved_doc_id = normalize_doc_id(docId)
    normalized_insert_para_id = parse_int_like(insertParaID)
    if normalized_insert_para_id is None:
        raise ValueError(
            "generate_document requires insertParaID. Use 0 to insert at the document start, or use a real paraID from read_document/search_document to insert after that paragraph."
        )
    if insertScope not in ("after_paragraph", "after_table"):
        raise ValueError("insertScope must be after_paragraph or after_table")
    if normalized_insert_para_id == 0 and insertScope == "after_table":
        raise ValueError("after_table requires a paragraph ID in the containing table, not 0")

    doc_dict = document.model_dump()
    ensure_image_payload_shape(doc_dict)
    para_count, table_count, image_count = count_generated_blocks(doc_dict)
    generated_message = _format_generated_document_message(para_count, table_count, image_count)

    doc_dict["insertParaID"] = normalized_insert_para_id
    doc_dict["insertScope"] = insertScope
    doc_dict["docId"] = resolved_doc_id

    request = EditorRequest()
    response = request.send("json", content=doc_dict, docId=resolved_doc_id)
    last_paragraph = normalize_paragraph_location((response or {}).get("lastParagraph"))
    result = request.mutation_result(
        response,
        docId=resolved_doc_id,
        insertParaID=normalized_insert_para_id,
        insertScope=insertScope,
        generated={"paragraphCount": para_count, "tableCount": table_count, "imageCount": image_count},
        lastParagraph=last_paragraph,
        warning=(
            "Frontend response timed out or is unavailable. Do not repeat generate_document because the content may already be inserted; "
            "use read_document to locate the actual ending paragraph."
        ),
    )
    if last_paragraph and response and not result.get("error"):
        next_scope = response.get("nextInsertScope", "after_paragraph")
        if next_scope not in ("after_paragraph", "after_table"):
            next_scope = "after_paragraph"
        result["nextInsertScope"] = next_scope
        result["meaning"] = (
            "lastParagraph is the final physical paragraph created by this generate_document call. "
            f"Use lastParagraph.paraID and insertScope={next_scope} when appending immediately after this generated block."
        )

    if result["success"] is True:
        content = generated_message
    elif result.get("error"):
        content = f"⚠️ 文档生成失败：{result['error']}"
    else:
        content = "⚠️ 文档生成结果未确认，请重新读取文档核对"
    request.emit("generate_complete", content=content, docId=resolved_doc_id, insertParaID=normalized_insert_para_id)
    return result


def build_generate_document(description: str):
    """根据传入的 description 构造 generate_document 工具实例。"""

    @tool(description=description)
    def generate_document(
        document: DocumentOutput,
        insertParaID: RequiredParaIdInput,
        docId: DocIdInput = 0,
        insertScope: GenerationInsertScope = "after_paragraph",
    ) -> dict:
        """Generate a formatted document JSON for insertion into the Word document.

        Args:
            document: The document content to generate.
            insertParaID: Required insertion anchor. Use 0 to insert at the document start;
                a nonzero value inserts after the paragraph whose paraID equals that value.
            docId: Document ID (int-like). Positive/negative are both allowed. 0 means current active document.
            insertScope: after_paragraph inserts in the same cell for a table paragraph;
                after_table explicitly inserts outside the containing table.
        """
        return _generate_document_impl(document, docId, insertParaID, insertScope)

    return generate_document


def _delete_document_impl(startParaID: ParaIdInput, endParaID: ParaIdInput = None, docId: DocIdInput = 0) -> dict:
    """delete_document 的核心逻辑。"""
    resolved_doc_id = normalize_doc_id(docId)
    start_id = parse_int_like(startParaID)
    end_id = start_id if endParaID is None else parse_int_like(endParaID)
    if start_id in (None, 0) or end_id in (None, 0):
        return {
            "success": False,
            "requestedCount": 0,
            "deletedCount": 0,
            "error": "Provide valid startParaID/endParaID from a current read; indices and paraIDs lists are not supported",
        }

    request = EditorRequest()
    response = request.send(
        "delete_document",
        content=f"🗑️ 正在删除段落范围 {start_id} → {end_id}",
        startParaID=start_id,
        endParaID=end_id,
        docId=resolved_doc_id,
    )
    reply = response or {}
    deleted_count = parse_int_like(reply.get("deletedCount"))
    missing = reply.get("missingParaIDs")
    failed = reply.get("failedParaIDs")
    result = request.mutation_result(
        response,
        docId=resolved_doc_id,
        startParaID=start_id,
        endParaID=end_id,
        requestedCount=parse_int_like(reply.get("requestedCount")),
        deletedCount=max(0, deleted_count) if deleted_count is not None else None,
        missingParaIDs=missing if isinstance(missing, list) else [],
        failedParaIDs=failed if isinstance(failed, list) else [],
        replacementInsertParaID=parse_int_like(reply.get("replacementInsertParaID")),
        warning=(
            "Frontend response timed out or is unavailable. Do not repeat the same delete blindly; "
            "read the affected area and verify the remaining range before retrying."
        ),
    )
    for key in ("requiresRead", "paragraph", "deletedParaIDs", "deletedTableCount"):
        if key in reply:
            result[key] = reply[key]

    if result["success"] is True:
        content = f"🗑️ 已删除 {result['deletedCount']} 个段落"
    elif result.get("error"):
        content = f"⚠️ 删除段落失败: {result['error']}"
    else:
        content = "⚠️ 删除结果未确认，请重新读取文档核对"
    request.emit("delete_complete", content=content, docId=resolved_doc_id, deletedCount=result["deletedCount"])
    return result


def build_delete_document(description: str):
    """根据传入的 description 构造 delete_document 工具实例。"""

    @tool(description=description)
    def delete_document(startParaID: int | str, endParaID: ParaIdInput = None, docId: DocIdInput = 0) -> dict:
        """Delete one inclusive, document-ordered paragraph range, including complete tables.

        Args:
            startParaID: First paragraph ID from a current read. Not an index or numeric ordering key.
            endParaID: Last paragraph ID (inclusive). Defaults to startParaID for one paragraph.
            docId: Target document ID; 0 means current active document.
        """
        return _delete_document_impl(startParaID, endParaID, docId)

    return delete_document


def _edit_document_impl(
    paraID: RequiredParaIdInput, runs: list[Run], docId: DocIdInput, styles: dict | None = None
) -> dict:
    """edit_document 的核心逻辑：替换一个段落的内容，保留段落本身及其 pStyle。"""
    resolved_doc_id = normalize_doc_id(docId)
    normalized_para_id = parse_int_like(paraID)
    if normalized_para_id is None:
        return {
            "success": False,
            "docId": resolved_doc_id,
            "paraID": None,
            "error": "edit_document requires a valid integer paraID",
        }
    if not isinstance(runs, list):
        return {
            "success": False,
            "docId": resolved_doc_id,
            "paraID": normalized_para_id,
            "error": "edit_document requires runs to be a list",
        }

    normalized_runs = []
    unsupported_runs = []
    for run in runs:
        if isinstance(run, Run):
            run_dict = run.model_dump(exclude_none=True)
        elif isinstance(run, dict):
            run_dict = {k: v for k, v in run.items() if v is not None}
        else:
            continue
        if run_dict.get("formulaError") is not None:
            return {
                "success": False,
                "docId": resolved_doc_id,
                "paraID": normalized_para_id,
                "error": "An unreadable formula cannot be reused as a replacement run",
            }
        if run_dict.get("text") is None and run_dict.get("formula") is None:
            if run_dict.get("url"):
                unsupported_runs.append(run_dict.get("url"))
            continue
        if "\n" in str(run_dict.get("text", "")) or "\r" in str(run_dict.get("text", "")):
            return {
                "success": False,
                "docId": resolved_doc_id,
                "paraID": normalized_para_id,
                "error": "edit_document runs.text must not contain newline characters; use separate paragraphs instead",
            }
        style_ref = run_dict.get("rStyle")
        if style_ref is not None:
            style = (styles or {}).get(style_ref) if isinstance(style_ref, str) else None
            if not isinstance(style, list) or len(style) != 11:
                return {
                    "success": False,
                    "docId": resolved_doc_id,
                    "paraID": normalized_para_id,
                    "errorCode": "unresolved_character_style",
                    "requiresRead": True,
                    "error": f"无法解析字符样式 {style_ref}。请 read_document(full) 读取该文档，使用最近返回的 rStyle；尚未修改文档。",
                }
            # Resolve only rStyle. pStyle and paragraph marks are never edited.
            run_dict["rStyle"] = list(style)
        normalized_runs.append(run_dict)

    if unsupported_runs:
        return {
            "success": False,
            "docId": resolved_doc_id,
            "paraID": normalized_para_id,
            "error": "edit_document 支持文本和 WPS 公式 runs，不支持图片 runs",
        }

    request = EditorRequest()
    response = request.send(
        "edit_document",
        content=f"✏️ 正在替换段落 {normalized_para_id} 的内容",
        paraID=normalized_para_id,
        runs=normalized_runs,
        docId=resolved_doc_id,
    )
    result = request.mutation_result(
        response,
        docId=resolved_doc_id,
        paraID=normalized_para_id,
        runCount=len(normalized_runs),
        warning=(
            "Frontend response timed out or is unavailable. Do not repeat edit_document blindly; "
            "use read_document to verify the paragraph content."
        ),
    )
    if response is None:
        result.update(errorCode="frontend_confirmation_missing", requiresRead=True)
    else:
        for key in ("requiresRead", "paragraph"):
            if key in response:
                result[key] = response[key]

    if result["success"] is True:
        content = f"✏️ 文档已修改（段落 {normalized_para_id}）"
    elif result["success"] is None:
        content = f"⚠️ 段落 {normalized_para_id} 尚未收到前端确认，修改结果需要核实"
    else:
        content = f"⚠️ 段落 {normalized_para_id} 更新失败"
    request.emit("edit_complete", content=content, docId=resolved_doc_id, paraID=normalized_para_id)
    return result


def build_edit_document(description: str):
    """根据传入的 description 构造 edit_document 工具实例。"""

    @tool(description=description)
    def edit_document(
        paraID: RequiredParaIdInput,
        runs: list[Run],
        docId: DocIdInput = 0,
        runtime: ToolRuntime = None,
    ) -> dict:
        """Replace the text runs of one existing paragraph while preserving its paragraph style.

        Args:
            paraID: Existing paragraph ID from read_document/search_document.
            runs: New text and WPS LaTeX formula runs. Use an empty list to clear the paragraph content.
            docId: Document ID (int-like). 0 means the active document.
        """
        styles = document_character_styles(runtime.state, docId) if runtime is not None else {}
        return _edit_document_impl(paraID, runs, docId, styles)

    return edit_document
