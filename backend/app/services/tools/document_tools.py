from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import importlib
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen

from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.config import get_stream_writer
from pydantic import Field

from app.core.config import get_temp_dir, get_wence_data_dir, get_wence_project_dir
from app.core.logging import get_logger
from app.services.document import normalize_document_meta
from app.services.document_view import MAX_VIEW_PAGES, RENDER_DPI, ViewMode, view_images
from app.services.templates import MAX_INSTRUCTIONS_LENGTH
from app.services.word_sections import SectionEdit

from .callback import (
    _current_chat_id,
    _pending_loops,
    _pending_tool_requests,
    is_stop_requested,
    wait_for_tool_response,
)
from .prompts import get_tool_description
from .schemas import DocumentOutput, DocumentQuery, GenerationInsertScope, PageMarginsCm, Run

logger = get_logger(__name__)


# 返回给 LLM 的文档 JSON 最大字符数（超过则进入精简模式）
_MAX_DOC_JSON_CHARS = 100_000


DocIdInput = int | str | None
RequiredDocIdInput = int | str
ParaIdInput = int | str | None
RequiredParaIdInput = int | str
BreakType = Literal["wdLineBreak", "wdPageBreak", "wdSectionBreakNextPage"]


def _parse_int_like(value: object) -> int | None:
    """Parse int-like values from int/str (supports signed numbers)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if re.fullmatch(r"[+-]?\d+", text):
            try:
                return int(text)
            except Exception:
                return None
    return None


def _normalize_doc_id(doc_id: DocIdInput) -> int:
    """Normalize docId to integer, fallback to 0 (active document)."""
    parsed = _parse_int_like(doc_id)
    return parsed if parsed is not None else 0


def _normalize_required_doc_id(doc_id: RequiredDocIdInput) -> int:
    """Normalize a required docId and reject invalid values."""
    parsed = _parse_int_like(doc_id)
    if parsed is None:
        raise ValueError("docId is required and must be an integer or numeric string")
    return parsed


def _normalize_para_id(para_id: ParaIdInput) -> int | None:
    """Normalize paraID to integer; invalid values return None."""
    return _parse_int_like(para_id)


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


def _wait_for_frontend_response(request_id: str, timeout: float = 60) -> dict | None:
    """Wait synchronously for a requestId-correlated frontend tool result."""
    chat_id = _current_chat_id.get(None)
    if not chat_id or is_stop_requested(chat_id):
        return None
    loop = _pending_loops.get(chat_id)
    if not loop:
        return None
    future = asyncio.run_coroutine_threadsafe(
        wait_for_tool_response(chat_id, request_id, timeout=timeout),
        loop,
    )
    try:
        return future.result(timeout=timeout + 5)
    except (TimeoutError, concurrent.futures.TimeoutError):
        logger.warning("[DocumentTool] ⏰ 等待前端操作结果超时 requestId=%s", request_id)
        return None
    except Exception as exc:
        logger.error("[DocumentTool] ❌ 等待前端操作结果失败 requestId=%s: %s", request_id, exc)
        return None


def _normalize_frontend_paragraph_location(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    para_id = _parse_int_like(value.get("paraID"))
    para_index = _parse_int_like(value.get("paraIndex"))
    if para_id is None or para_index is None:
        return None
    page_start = _parse_int_like(value.get("pageStart"))
    page_end = _parse_int_like(value.get("pageEnd"))
    location = {
        "paraID": para_id,
        "paraIndex": para_index,
    }
    if page_start is not None and page_end is not None:
        location["pageStart"] = page_start
        location["pageEnd"] = page_end
    return location


# region 图片 / 文档辅助


def _download_remote_image(url: str) -> str | None:
    """Download remote image URL to local wence_data/project/temp and return local path."""
    try:
        parsed = urlparse(url)
        ext = Path(parsed.path).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}:
            ext = ".png"

        temp_dir = get_temp_dir()
        filename = f"image_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{ext}"
        file_path = temp_dir / filename

        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=20) as resp:
            file_path.write_bytes(resp.read())
        return str(file_path)
    except Exception as e:
        logger.error(f"[generate_document] ⚠️ 下载图片失败: {e}")
        return None


def _save_data_image(data_url: str) -> str | None:
    """Decode data:image URL to local file path."""
    try:
        match = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", data_url, flags=re.DOTALL)
        if not match:
            return None

        ext_map = {
            "jpeg": ".jpg",
            "jpg": ".jpg",
            "png": ".png",
            "gif": ".gif",
            "svg+xml": ".svg",
            "webp": ".webp",
            "bmp": ".bmp",
        }
        ext = ext_map.get(match.group(1).lower(), ".png")

        temp_dir = get_temp_dir()
        filename = f"image_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{ext}"
        file_path = temp_dir / filename

        raw = base64.b64decode(match.group(2), validate=False)
        file_path.write_bytes(raw)
        return str(file_path)
    except Exception as e:
        logger.error(f"[generate_document] ⚠️ 保存 base64 图片失败: {e}")
        return None


def _resolve_local_image_path(path_or_url: str) -> str | None:
    """Resolve local image path from raw path / file:// URL / project-relative path."""
    raw = str(path_or_url or "").strip()
    if not raw:
        return None

    try:
        candidate_str = raw
        if raw.lower().startswith("file://"):
            parsed = urlparse(raw)
            decoded_path = unquote(parsed.path or "")
            if parsed.netloc:
                # UNC path, e.g. file://server/share/a.png
                decoded_path = f"//{parsed.netloc}{decoded_path}"
            # Windows drive path in file URL can become /C:/...
            if re.match(r"^/[a-zA-Z]:/", decoded_path):
                decoded_path = decoded_path[1:]
            candidate_str = decoded_path or ""

        if not candidate_str:
            return None

        candidate = Path(candidate_str).expanduser()
        if not candidate.is_absolute():
            candidate = get_wence_project_dir() / candidate
        candidate = candidate.resolve(strict=False)
        if candidate.exists() and candidate.is_file():
            return str(candidate)
    except Exception:
        return None

    return None


def _to_positive_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
        if number > 0:
            return number
    except Exception:
        pass
    return None


def _read_image_size(path: str) -> tuple[float, float] | None:
    """Read image intrinsic width/height by Pillow when available."""
    try:
        pil_image_module = importlib.import_module("PIL.Image")
        open_image = getattr(pil_image_module, "open", None)
        if open_image is None:
            return None
        with open_image(path) as image:
            width, height = image.size
            if width > 0 and height > 0:
                return float(width), float(height)
    except Exception:
        return None
    return None


def _ensure_image_payload_shape(doc_dict: dict) -> None:
    """Normalize image runs to a single `url` field and resolve local paths when possible."""
    paragraphs = doc_dict.get("paragraphs")
    if not isinstance(paragraphs, list):
        return

    for para in paragraphs:
        if not isinstance(para, dict):
            continue
        runs = para.get("runs")
        if not isinstance(runs, list):
            continue

        for run in runs:
            if not isinstance(run, dict):
                continue
            if run.get("text") is not None or run.get("formula") is not None:
                continue

            # 这里是图片 run（无 text 字段）
            run.setdefault("type", "inline")
            raw_url = str(run.get("url") or "").strip()

            normalized_url = raw_url
            if raw_url.startswith("data:image/"):
                local_path = _save_data_image(raw_url)
                if local_path:
                    normalized_url = local_path
            elif raw_url.startswith("http://") or raw_url.startswith("https://"):
                local_path = _download_remote_image(raw_url)
                if local_path:
                    normalized_url = local_path
            elif raw_url:
                local_path = _resolve_local_image_path(raw_url)
                if local_path:
                    normalized_url = local_path

            if normalized_url:
                run["url"] = normalized_url
            else:
                run.pop("url", None)

            if run.get("url") and _resolve_local_image_path(str(run.get("url") or "")) is None:
                logger.error(f"[generate_document] ⚠️ 图片未获取到本地路径，可能插入失败: url={run.get('url')}")

            # 若宽高缺失，则按原图尺寸/比例补齐，避免拉伸变形
            width_value = _to_positive_float(run.get("width"))
            height_value = _to_positive_float(run.get("height"))
            has_width = width_value is not None
            has_height = height_value is not None
            if has_width and has_height:
                continue
            local_image_path = _resolve_local_image_path(str(run.get("url") or ""))
            if not local_image_path:
                continue
            image_size = _read_image_size(local_image_path)
            if not image_size:
                continue
            native_width, native_height = image_size
            if native_width <= 0 or native_height <= 0:
                continue

            # 两边都缺失：使用图片原始尺寸
            if not has_width and not has_height:
                run["width"] = native_width
                run["height"] = native_height
                continue

            # 仅缺一边：按原图比例推导另一边，避免破坏长宽比
            if has_width and not has_height and width_value is not None:
                run["height"] = width_value * native_height / native_width
                continue
            if has_height and not has_width and height_value is not None:
                run["width"] = height_value * native_width / native_height


def _save_generated_document_json(doc_dict: dict) -> str | None:
    """将生成的文档 JSON 持久化到 wence_data/json 目录。"""
    try:
        json_dir = get_wence_data_dir() / "json"
        json_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y-%m-%dT%H-%M-%S-%f")[:-3]
        filename = f"document_{timestamp}.json"
        file_path = json_dir / filename

        json_str = json.dumps(doc_dict, ensure_ascii=False, indent=2)
        file_path.write_text(json_str, encoding="utf-8")
        return str(file_path)
    except Exception as e:
        logger.error(f"[generate_document] ⚠️ 保存 JSON 文件失败: {e}")
        return None


def _order_document_blocks(doc_json: dict) -> dict:
    """Normalize read_document output to one verified ordered paragraph/table block stream.

    New clients already return ordered table blocks inside ``paragraphs``. The
    legacy top-level ``tables`` conversion remains here for compatibility with
    older clients and in-flight sessions.
    """
    paragraphs = doc_json.get("paragraphs", [])
    tables = doc_json.get("tables", [])
    if not isinstance(paragraphs, list) or not isinstance(tables, list) or not tables:
        result = dict(doc_json)
        result.pop("tables", None)
        result["paragraphs"] = paragraphs if isinstance(paragraphs, list) else []
        return result

    positioned: list[tuple[int, int, dict]] = []
    unpositioned_tables: list[dict] = []
    sequence = 0
    table_ranges: list[tuple[int, int]] = []
    for table in tables:
        if not isinstance(table, dict):
            continue
        start = _parse_int_like(table.get("paraIndex"))
        end = _parse_int_like(table.get("endParaIndex"))
        if start is not None and start >= 0:
            table_ranges.append((start, end if end is not None and end >= start else start))

    for paragraph in paragraphs:
        if not isinstance(paragraph, dict):
            continue
        para_index = _parse_int_like(paragraph.get("paraIndex"))
        if paragraph.get("inTable") is True or (
            para_index is not None and any(start <= para_index <= end for start, end in table_ranges)
        ):
            # The table block already represents these physical cell paragraphs.
            continue
        if para_index is None:
            # Paragraphs already arrive in document order. Use their sequence only when
            # the frontend omitted paraIndex; this never determines a table position.
            para_index = sequence
        positioned.append((para_index, 1, paragraph))
        sequence += 1

    for table in tables:
        if not isinstance(table, dict):
            continue
        para_index = _parse_int_like(table.get("paraIndex"))
        if para_index is None or para_index < 0:
            unpositioned_tables.append(table)
            continue
        positioned.append((para_index, 0, {"tables": [table]}))

    positioned.sort(key=lambda item: (item[0], item[1]))
    ordered_blocks = [item[2] for item in positioned]
    if unpositioned_tables:
        logger.warning(
            "[read_document] %s 个表格缺少有效 paraIndex，无法确定其段落位置，已附加到有序流末尾",
            len(unpositioned_tables),
        )
        ordered_blocks.extend({"tables": [table]} for table in unpositioned_tables)

    result = dict(doc_json)
    result.pop("tables", None)
    result["paragraphs"] = ordered_blocks
    return result


def _compact_doc_json(doc_json: dict) -> str:
    """Compact document JSON while preserving the ordered paragraph/table block stream."""
    ordered_doc = _order_document_blocks(doc_json)
    ordered_doc.pop("meta", None)
    full = json.dumps(ordered_doc, ensure_ascii=False)
    if len(full) <= _MAX_DOC_JSON_CHARS:
        return full

    compact = {"paragraphs": [], "_compacted": True}
    for block in ordered_doc.get("paragraphs", []):
        if not isinstance(block, dict):
            continue
        if isinstance(block.get("tables"), list):
            compact_tables = []
            for table in block["tables"]:
                if not isinstance(table, dict):
                    continue
                table_compact = {
                    "paraIndex": table.get("paraIndex"),
                    "endParaIndex": table.get("endParaIndex"),
                    **{key: table[key] for key in ("paraID", "endParaID", "pageStart", "pageEnd") if key in table},
                }
                rows = []
                formula_cells = []
                for row in table.get("cells", []):
                    cells = []
                    structured_cells = []
                    for cell in row:
                        if isinstance(cell, dict):
                            paragraphs = [
                                {
                                    **{key: para[key] for key in ("paraID", "paraIndex") if key in para},
                                    "runs": [
                                        {key: run[key] for key in ("text", "formula", "formulaError") if key in run}
                                        for run in para.get("runs", [])
                                        if isinstance(run, dict)
                                    ],
                                }
                                for para in cell.get("paragraphs") or []
                                if isinstance(para, dict)
                            ]
                            structured_cells.append(
                                {"paragraphs": paragraphs} if paragraphs else {"text": cell.get("text", "")}
                            )
                            cell_text = cell.get("text", "")
                            if not cell_text and cell.get("paragraphs"):
                                cell_text = "".join(
                                    "".join(
                                        run.get("text", "") if isinstance(run, dict) else str(run)
                                        for run in paragraph.get("runs", [])
                                    )
                                    for paragraph in cell.get("paragraphs", [])
                                )
                            cells.append(cell_text)
                        else:
                            cells.append(str(cell))
                            structured_cells.append({"text": str(cell)})
                    rows.append(cells)
                    formula_cells.append(structured_cells)
                if any(
                    "formula" in run or "formulaError" in run
                    for row in formula_cells
                    for cell in row
                    for para in cell.get("paragraphs", [])
                    for run in para["runs"]
                ):
                    table_compact["cells"] = formula_cells
                else:
                    table_compact["cellTexts"] = rows
                compact_tables.append(table_compact)
            if compact_tables:
                compact["paragraphs"].append({"tables": compact_tables})
            continue

        para_compact = {"paraIndex": block.get("paraIndex"), "paraID": block.get("paraID"), "runs": []}
        if block.get("pageStart") is not None and block.get("pageEnd") is not None:
            para_compact["pageStart"] = block["pageStart"]
            para_compact["pageEnd"] = block["pageEnd"]
        for r in block.get("runs", []):
            if isinstance(r, dict):
                if r.get("formula") is not None:
                    para_compact["runs"].append({"formula": r["formula"]})
                elif r.get("formulaError") is not None:
                    para_compact["runs"].append({"formulaError": r["formulaError"]})
                elif r.get("text") is not None:
                    para_compact["runs"].append({"text": r.get("text", ""), "rStyle": r.get("rStyle")})
                else:
                    img_info = {
                        k: v
                        for k, v in r.items()
                        if k
                        in (
                            "url",
                            "width",
                            "height",
                            "left",
                            "top",
                            "wrapType",
                            "altText",
                        )
                        and v is not None
                    }
                    if img_info:
                        para_compact["runs"].append(img_info)
        compact["paragraphs"].append(para_compact)

    for key in ("hasTOC", "tocFieldCode"):
        if key in ordered_doc:
            compact[key] = ordered_doc[key]

    result = json.dumps(compact, ensure_ascii=False)
    logger.debug(f"[read_document] 📦 文档过大 ({len(full)} chars)，已精简为 {len(result)} chars（纯文本模式）")
    return result


# endregion


# region 工具实现（裸函数 + 工厂）


@tool(description=get_tool_description("list_document"))
def list_document() -> dict:
    request_id = str(uuid.uuid4())
    writer = get_stream_writer()
    writer({"type": "list_document", "requestId": request_id, "content": "📋 正在获取打开的文档列表"})

    def fail(error: str) -> dict:
        writer({
            "type": "list_document_complete",
            "requestId": request_id,
            "success": False,
            "content": f"⚠️ 文档列表获取失败：{error}",
        })
        return {"success": False, "error": error}

    result = _wait_for_frontend_response(request_id)
    if not result or result.get("error") or result.get("success") is False:
        return fail((result or {}).get("error") or "编辑器未确认文档列表")
    documents = result.get("documents")
    if not isinstance(documents, list):
        return fail("编辑器返回了无效的文档列表")
    documents = normalize_document_meta(documents)
    active_id = _parse_int_like(result.get("activeDocumentId"))
    writer({
        "type": "list_document_complete",
        "requestId": request_id,
        "success": True,
        "count": len(documents),
        "content": f"✅ 文档列表获取完成（共 {len(documents)} 篇文档）",
    })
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
    resolved_doc_id = _normalize_required_doc_id(docId)
    read_mode = "lightweight" if mode == "lightweight" else "full"
    startParaID = _normalize_para_id(startParaID)
    endParaID = _normalize_para_id(endParaID)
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

    request_id = str(uuid.uuid4())
    writer = get_stream_writer()
    writer(
        {
            "type": "read_document",
            "requestId": request_id,
            "content": f"📑 正在读取文档（{range_desc}）",
            "startParaIndex": startParaIndex,
            "endParaIndex": endParaIndex,
            "startParaID": startParaID,
            "endParaID": endParaID,
            "docId": resolved_doc_id,
            "mode": read_mode,
        }
    )

    def read_failed(error: str) -> tuple[str, None]:
        writer({
            "type": "read_complete",
            "requestId": request_id,
            "docId": resolved_doc_id,
            "success": False,
            "content": f"⚠️ 读取文档失败: {error}",
        })
        return json.dumps(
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
        ), None

    result = _wait_for_frontend_response(request_id)
    if not result or result.get("error") or result.get("success") is False:
        return read_failed((result or {}).get("error") or "编辑器未确认读取结果")
    document = result.get("documentJson")
    if not isinstance(document, dict) or not (
        isinstance(document.get("paragraphs"), list) or isinstance(document.get("tables"), list)
    ):
        return read_failed("编辑器未返回有效的文档内容")
    # Document identity is internal evidence for follow-up tools, not body content.
    legacy_meta = document.get("meta")
    actual_id = _parse_int_like(result.get("documentId"))
    if actual_id is None and isinstance(legacy_meta, dict):
        actual_id = _parse_int_like(legacy_meta.get("documentId"))
    if actual_id is not None and resolved_doc_id not in (0, actual_id):
        return read_failed("编辑器返回了不同的文档")
    try:
        content = _compact_doc_json(document)
    except (AttributeError, TypeError, ValueError) as exc:
        return read_failed(f"无法解析编辑器返回的文档内容：{exc}")
    writer({
        "type": "read_complete",
        "requestId": request_id,
        "docId": resolved_doc_id,
        "success": True,
        "content": f"📑 文档读取完成（{range_desc}）",
    })
    return content, {"documentId": actual_id} if actual_id is not None else None


def _generate_document_impl(
    document: DocumentOutput,
    docId: DocIdInput,
    insertParaID: RequiredParaIdInput,
    insertScope: GenerationInsertScope = "after_paragraph",
) -> dict:
    """generate_document 的核心逻辑。"""
    resolved_doc_id = _normalize_doc_id(docId)
    normalized_insert_para_id = _normalize_para_id(insertParaID)
    if normalized_insert_para_id is None:
        raise ValueError(
            "generate_document requires insertParaID. Use 0 to insert at the document start, or use a real paraID from read_document/search_document to insert after that paragraph."
        )
    if insertScope not in ("after_paragraph", "after_table"):
        raise ValueError("insertScope must be after_paragraph or after_table")
    if normalized_insert_para_id == 0 and insertScope == "after_table":
        raise ValueError("after_table requires a paragraph ID in the containing table, not 0")

    doc_dict = document.model_dump()
    _ensure_image_payload_shape(doc_dict)
    ordered_blocks = doc_dict.get("paragraphs", [])
    paragraph_blocks = [block for block in ordered_blocks if isinstance(block, dict) and "runs" in block]
    table_blocks = [block for block in ordered_blocks if isinstance(block, dict) and "tables" in block]
    para_count = len(paragraph_blocks)
    table_count = sum(len(block.get("tables", [])) for block in table_blocks)
    image_count = 0
    for p in paragraph_blocks:
        for r in p.get("runs", []):
            if isinstance(r, dict) and r.get("url") and r.get("text") is None:
                image_count += 1

    generated_message = _format_generated_document_message(para_count, table_count, image_count)

    doc_dict["insertParaID"] = normalized_insert_para_id
    doc_dict["insertScope"] = insertScope
    doc_dict["docId"] = resolved_doc_id

    writer = get_stream_writer()
    request_id = str(uuid.uuid4())
    frontend_result = None
    if writer:
        writer(
            {
                "type": "json",
                "content": doc_dict,
                "docId": resolved_doc_id,
                "requestId": request_id,
            }
        )
        frontend_result = _wait_for_frontend_response(request_id)

    stopped = bool(frontend_result) and (
        frontend_result.get("type") == "stop" or frontend_result.get("error") == "stopped_by_user"
    )
    frontend_error = frontend_result.get("error") if isinstance(frontend_result, dict) else None
    frontend_success = frontend_result.get("success") if isinstance(frontend_result, dict) else None
    last_paragraph = _normalize_frontend_paragraph_location(
        frontend_result.get("lastParagraph") if isinstance(frontend_result, dict) else None
    )

    result = {
        "success": False
        if stopped or frontend_success is False or frontend_error
        else (True if frontend_success is True else None),
        "docId": resolved_doc_id,
        "insertParaID": normalized_insert_para_id,
        "insertScope": insertScope,
        "generated": {
            "paragraphCount": para_count,
            "tableCount": table_count,
            "imageCount": image_count,
        },
        "lastParagraph": last_paragraph,
        "requestId": request_id,
    }
    if stopped:
        result["error"] = "stopped_by_user"
    elif frontend_error:
        result["error"] = str(frontend_error)
    elif frontend_result is None:
        result["warning"] = (
            "Frontend response timed out or is unavailable. Do not repeat generate_document because the content may already be inserted; "
            "use read_document to locate the actual ending paragraph."
        )
    elif last_paragraph:
        next_scope = frontend_result.get("nextInsertScope", "after_paragraph")
        if next_scope not in ("after_paragraph", "after_table"):
            next_scope = "after_paragraph"
        result["nextInsertScope"] = next_scope
        result["meaning"] = (
            "lastParagraph is the final physical paragraph created by this generate_document call. "
            f"Use lastParagraph.paraID and insertScope={next_scope} when appending immediately after this generated block."
        )

    if writer:
        writer(
            {
                "type": "generate_complete",
                "content": generated_message if result["success"] is True else (
                    f"⚠️ 文档生成失败：{result.get('error')}" if result.get("error")
                    else "⚠️ 文档生成结果未确认，请重新读取文档核对"
                ),
                "docId": resolved_doc_id,
                "insertParaID": normalized_insert_para_id,
                "requestId": request_id,
            }
        )
    return result


def _search_document_impl(query: DocumentQuery, docId: RequiredDocIdInput) -> str:
    """search_document 的核心逻辑。"""
    resolved_doc_id = _normalize_required_doc_id(docId)

    query_dict = query.model_dump(exclude_none=True)
    query_type = query_dict.get("type", "run")
    filters = query_dict.get("filters", {})
    filter_desc = ", ".join(f"{k}={v}" for k, v in filters.items())
    writer = get_stream_writer()
    if writer:
        writer(
            {
                "type": "search_document",
                "content": f"🔍 正在搜索文档: {filter_desc}",
                "query": query_dict,
                "docId": resolved_doc_id,
            }
        )
    logger.debug(f"[search_document] 请求前端搜索文档 (type={query_type}, filters={filters}, docId={resolved_doc_id})")

    chat_id = _current_chat_id.get(None)
    if is_stop_requested(chat_id):
        logger.debug("[search_document] ⛔ 检测到停止请求，终止搜索")
        return '{"matches": [], "matchCount": 0, "error": "stopped_by_user"}'

    if chat_id:
        q = _pending_tool_requests.get(chat_id)
        if q:
            logger.debug(f"[search_document] WebSocket 模式，等待前端回传查询结果 (session={chat_id})")
            loop = _pending_loops.get(chat_id)
            if loop:
                future = asyncio.run_coroutine_threadsafe(
                    asyncio.wait_for(q.get(), timeout=30),
                    loop,
                )
                try:
                    result = future.result(timeout=35)
                    if result.get("type") == "stop" or result.get("error") == "stopped_by_user":
                        logger.debug("[search_document] ⛔ 用户已停止，终止搜索")
                        return '{"matches": [], "matchCount": 0, "error": "stopped_by_user"}'
                    matches = result.get("matches", [])
                    match_count = result.get("matchCount", 0)

                    matched_para_indices: list[int] = []
                    matched_para_ids: list[int] = []
                    for m in matches:
                        if not isinstance(m, dict):
                            continue
                        para_idx = m.get("paragraphIndex")
                        para_id = m.get("paragraphId")
                        if isinstance(para_idx, int):
                            matched_para_indices.append(para_idx)
                        if isinstance(para_id, int):
                            matched_para_ids.append(para_id)
                    matched_para_indices = sorted(set(matched_para_indices))
                    if isinstance(result.get("matchedParaIDs"), list):
                        matched_para_ids.extend([pid for pid in result.get("matchedParaIDs") if isinstance(pid, int)])
                    matched_para_ids = sorted(set(matched_para_ids))

                    suggested_read_ranges: list[dict[str, int]] = []
                    seen_range_keys: set[tuple[str, int]] = set()
                    for m in matches:
                        if not isinstance(m, dict):
                            continue
                        para_id = m.get("paragraphId")
                        para_idx = m.get("paragraphIndex")
                        if isinstance(para_id, int):
                            key = ("id", para_id)
                            if key not in seen_range_keys:
                                suggested_read_ranges.append({"startParaID": para_id, "endParaID": para_id})
                                seen_range_keys.add(key)
                        elif isinstance(para_idx, int):
                            key = ("idx", para_idx)
                            if key not in seen_range_keys:
                                suggested_read_ranges.append({"startParaIndex": para_idx, "endParaIndex": para_idx})
                                seen_range_keys.add(key)
                        if len(suggested_read_ranges) >= 20:
                            break

                    if match_count > 0:
                        logger.debug(
                            f"[search_document] ✅ 查询完成，匹配 {match_count} 项，"
                            f"涉及段落索引 {matched_para_indices}，段落ID {matched_para_ids}"
                        )
                        if writer:
                            writer(
                                {
                                    "type": "query_complete",
                                    "content": (f"✅ 搜索完成，找到 {match_count} 处匹配"),
                                    "docId": resolved_doc_id,
                                }
                            )
                        return json.dumps(
                            {
                                "matches": matches,
                                "matchCount": match_count,
                                "matchedParaIndices": matched_para_indices,
                                "matchedParaIDs": matched_para_ids,
                                "suggestedReadRanges": suggested_read_ranges,
                                "coverageAdvice": "When multiple candidates are found, read nearby context around each candidate in paragraph-index order, and stop early once evidence is sufficient.",
                            },
                            ensure_ascii=False,
                        )

                    logger.warning("[search_document] ⚠️ 未找到匹配项")
                    if writer:
                        writer(
                            {
                                "type": "query_complete",
                                "content": "⚠️ 未找到匹配内容，建议更换关键词重试",
                                "docId": resolved_doc_id,
                            }
                        )
                    return json.dumps(
                        {
                            "matches": [],
                            "matchCount": 0,
                            "matchedParaIndices": [],
                            "matchedParaIDs": [],
                            "suggestedReadRanges": [],
                            "triedQuery": query_dict,
                            "retryAdvice": "Try alternative keywords (synonyms, abbreviations, section names, core terms).",
                        },
                        ensure_ascii=False,
                    )
                except (TimeoutError, concurrent.futures.TimeoutError):
                    logger.warning("[search_document] ⏰ 等待查询结果超时")
                    if writer:
                        writer({"type": "status", "content": "⏰ 搜索超时", "docId": resolved_doc_id})
                    return '{"matches": [], "matchCount": 0, "error": "timeout"}'
                except Exception as e:
                    logger.error(f"[search_document] ❌ 等待查询结果出错: {e}")
                    return '{"matches": [], "matchCount": 0, "error": "' + str(e) + '"}'

    logger.warning("[search_document] ⚠️ 非 WebSocket 模式，无法执行查询")
    return '{"matches": [], "matchCount": 0, "error": "non-websocket"}'


def _delete_document_impl(startParaID: ParaIdInput, endParaID: ParaIdInput = None, docId: DocIdInput = 0) -> dict:
    """delete_document 的核心逻辑。"""
    resolved_doc_id = _normalize_doc_id(docId)
    start_id = _normalize_para_id(startParaID)
    end_id = start_id if endParaID is None else _normalize_para_id(endParaID)
    if start_id in (None, 0) or end_id in (None, 0):
        return {
            "success": False,
            "requestedCount": 0,
            "deletedCount": 0,
            "error": "Provide valid startParaID/endParaID from a current read; indices and paraIDs lists are not supported",
        }

    writer = get_stream_writer()
    request_id = str(uuid.uuid4())
    frontend_result = None
    if writer:
        writer(
            {
                "type": "delete_document",
                "content": f"🗑️ 正在删除段落范围 {start_id} → {end_id}",
                "startParaID": start_id,
                "endParaID": end_id,
                "docId": resolved_doc_id,
                "requestId": request_id,
            }
        )
        frontend_result = _wait_for_frontend_response(request_id)

    logger.debug(
        f"[delete_document] 请求前端删除范围 (startParaID={start_id}, endParaID={end_id}, docId={resolved_doc_id})"
    )
    stopped = bool(frontend_result) and (
        frontend_result.get("type") == "stop" or frontend_result.get("error") == "stopped_by_user"
    )
    frontend_error = frontend_result.get("error") if isinstance(frontend_result, dict) else None
    frontend_success = frontend_result.get("success") if isinstance(frontend_result, dict) else None
    deleted_count = _parse_int_like(frontend_result.get("deletedCount") if isinstance(frontend_result, dict) else None)
    missing_para_ids = frontend_result.get("missingParaIDs", []) if isinstance(frontend_result, dict) else []
    if not isinstance(missing_para_ids, list):
        missing_para_ids = []
    failed_para_ids = frontend_result.get("failedParaIDs", []) if isinstance(frontend_result, dict) else []
    if not isinstance(failed_para_ids, list):
        failed_para_ids = []
    replacement_insert_para_id = _normalize_para_id(
        frontend_result.get("replacementInsertParaID") if isinstance(frontend_result, dict) else None
    )

    result = {
        "success": False
        if stopped or frontend_success is False or frontend_error
        else (True if frontend_success is True else None),
        "docId": resolved_doc_id,
        "startParaID": start_id,
        "endParaID": end_id,
        "requestedCount": _parse_int_like(frontend_result.get("requestedCount"))
        if isinstance(frontend_result, dict)
        else None,
        "deletedCount": max(0, deleted_count) if deleted_count is not None else None,
        "missingParaIDs": missing_para_ids,
        "failedParaIDs": failed_para_ids,
        "replacementInsertParaID": replacement_insert_para_id,
        "requestId": request_id,
    }
    if isinstance(frontend_result, dict):
        for key in ("requiresRead", "paragraph", "deletedParaIDs", "deletedTableCount"):
            if key in frontend_result:
                result[key] = frontend_result[key]
    if stopped:
        result["error"] = "stopped_by_user"
    elif frontend_error:
        result["error"] = str(frontend_error)
    elif frontend_result is None:
        result["warning"] = (
            "Frontend response timed out or is unavailable. Do not repeat the same delete blindly; "
            "read the affected area and verify the remaining range before retrying."
        )

    if writer:
        if result["success"] is True:
            content = f"🗑️ 已删除 {result['deletedCount']} 个段落"
        elif result.get("error"):
            content = f"⚠️ 删除段落失败: {result['error']}"
        else:
            content = "⚠️ 删除结果未确认，请重新读取文档核对"
        writer(
            {
                "type": "delete_complete",
                "content": content,
                "docId": resolved_doc_id,
                "requestId": request_id,
                "deletedCount": result["deletedCount"],
            }
        )
    return result


def _read_result_document_id(message: ToolMessage, data: dict) -> int | None:
    if isinstance(message.artifact, dict):
        actual = _parse_int_like(message.artifact.get("documentId"))
        if actual is not None:
            return actual
    # Older checkpoint histories stored this in the model-facing JSON.
    legacy = data.get("meta")
    return _parse_int_like(legacy.get("documentId")) if isinstance(legacy, dict) else None


def _document_character_styles(state: dict, doc_id: DocIdInput) -> dict:
    """Look up the latest style dictionary for this document in the tool's state."""
    meta = (state.get("request_context") or {}).get("document_meta") or []
    if isinstance(meta, dict):
        meta = [meta]
    active_id = _normalize_doc_id(meta[0].get("documentId")) if meta else 0
    messages = state.get("messages", [])
    turn_start = max((index for index, message in enumerate(messages) if isinstance(message, HumanMessage)), default=0)
    for message in reversed(messages[turn_start:]):
        if isinstance(message, ToolMessage) and message.name == "list_document" and message.status != "error":
            try:
                listing = json.loads(message.content) if isinstance(message.content, str) else message.content
            except (TypeError, ValueError):
                continue
            if isinstance(listing, dict) and listing.get("success"):
                active_id = _parse_int_like(listing.get("activeDocumentId")) or 0
                break
    target_id = _normalize_doc_id(doc_id) or active_id
    calls = {
        call["id"]: (call, index)
        for index, message in enumerate(messages)
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    }
    for message in reversed(messages):
        if not isinstance(message, ToolMessage) or message.status == "error":
            continue
        matched = calls.get(message.tool_call_id)
        if not matched:
            continue
        call, index = matched
        previous_id = _normalize_doc_id(call.get("args", {}).get("docId"))
        try:
            data = json.loads(message.content) if isinstance(message.content, str) else message.content
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("error"):
            continue
        actual_id = _read_result_document_id(message, data) if call["name"] == "read_document" else None
        if actual_id is not None:
            # Word's ID 0 is pane-relative, so it is not a stable document
            # identity across separate user turns.
            if (actual_id == 0 and index < turn_start) or actual_id != target_id or previous_id not in (0, actual_id):
                continue
        elif (previous_id == 0 and index < turn_start) or (previous_id or active_id) != target_id:
            continue
        if call["name"] == "read_document" and isinstance(data.get("styles"), dict):
            return data["styles"]
        if call["name"] == "generate_document" and data.get("success") is True:
            document = call.get("args", {}).get("document", {})
            if isinstance(document, dict) and isinstance(document.get("styles"), dict):
                return document["styles"]
    return {}


def _edit_document_impl(
    paraID: RequiredParaIdInput, runs: list[Run], docId: DocIdInput, styles: dict | None = None
) -> dict:
    """edit_document 的核心逻辑：替换一个段落的内容，保留段落本身及其 pStyle。"""
    resolved_doc_id = _normalize_doc_id(docId)
    normalized_para_id = _normalize_para_id(paraID)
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

    writer = get_stream_writer()
    request_id = str(uuid.uuid4())
    frontend_result = None
    if writer:
        writer(
            {
                "type": "edit_document",
                "content": f"✏️ 正在替换段落 {normalized_para_id} 的内容",
                "paraID": normalized_para_id,
                "runs": normalized_runs,
                "docId": resolved_doc_id,
                "requestId": request_id,
            }
        )
        frontend_result = _wait_for_frontend_response(request_id)

    stopped = bool(frontend_result) and (
        frontend_result.get("type") == "stop" or frontend_result.get("error") == "stopped_by_user"
    )
    frontend_error = frontend_result.get("error") if isinstance(frontend_result, dict) else None
    frontend_success = frontend_result.get("success") if isinstance(frontend_result, dict) else None
    result = {
        "success": False
        if stopped or frontend_success is False or frontend_error
        else (True if frontend_success is True else None),
        "docId": resolved_doc_id,
        "paraID": normalized_para_id,
        "runCount": len(normalized_runs),
        "requestId": request_id,
    }
    if isinstance(frontend_result, dict):
        for key in ("requiresRead", "paragraph"):
            if key in frontend_result:
                result[key] = frontend_result[key]
    if stopped:
        result["error"] = "stopped_by_user"
    elif frontend_error:
        result["error"] = str(frontend_error)
    elif frontend_result is None:
        result["warning"] = (
            "Frontend response timed out or is unavailable. Do not repeat edit_document blindly; "
            "use read_document to verify the paragraph content."
        )
        result["errorCode"] = "frontend_confirmation_missing"
        result["requiresRead"] = True

    if writer:
        if result["success"] is True:
            content = f"✏️ 文档已修改（段落 {normalized_para_id}）"
        elif result["success"] is None:
            content = f"⚠️ 段落 {normalized_para_id} 尚未收到前端确认，修改结果需要核实"
        else:
            content = f"⚠️ 段落 {normalized_para_id} 更新失败"
        writer(
            {
                "type": "edit_complete",
                "content": content,
                "docId": resolved_doc_id,
                "paraID": normalized_para_id,
                "requestId": request_id,
            }
        )
    return result


_BREAK_TYPES = {
    "wdLineBreak": "仅换行（Shift+Enter）",
    "wdPageBreak": "分页，下一页继续且保持页面设置",
    "wdSectionBreakNextPage": "下一页分节，可独立设置页眉、页脚、页码和纸张方向",
}


def _insert_break_impl(paraID: RequiredParaIdInput, breakType: BreakType | str, docId: RequiredDocIdInput = 0) -> dict:
    """在指定段落后插入换行、分页或下一页分节符。"""
    normalized_para_id = _normalize_para_id(paraID)
    if normalized_para_id is None:
        raise ValueError("insert_break requires a valid integer paraID")

    normalized_break_type = str(breakType or "").strip()
    if normalized_break_type not in _BREAK_TYPES:
        allowed = ", ".join(_BREAK_TYPES)
        raise ValueError(f"insert_break breakType must be one of: {allowed}")

    writer = get_stream_writer()
    request_id = str(uuid.uuid4())
    frontend_result = None
    if writer:
        writer(
            {
                "type": "insert_break",
                "docId": _normalize_required_doc_id(docId),
                "paraID": normalized_para_id,
                "breakType": normalized_break_type,
                "content": f"↩️ 已在段落 {normalized_para_id} 后插入{_BREAK_TYPES[normalized_break_type]}",
                "requestId": request_id,
            }
        )
        frontend_result = _wait_for_frontend_response(request_id)
    logger.debug(
        "[insert_break] 请求前端插入断行 (paraID=%s, breakType=%s)",
        normalized_para_id,
        normalized_break_type,
    )
    stopped = bool(frontend_result) and (
        frontend_result.get("type") == "stop" or frontend_result.get("error") == "stopped_by_user"
    )
    frontend_error = frontend_result.get("error") if isinstance(frontend_result, dict) else None
    frontend_success = frontend_result.get("success") if isinstance(frontend_result, dict) else None
    paragraph_after_break = _normalize_frontend_paragraph_location(
        frontend_result.get("paragraphAfterBreak") if isinstance(frontend_result, dict) else None
    )
    result = {
        "success": False
        if stopped or frontend_success is False or frontend_error
        else (True if frontend_success is True else None),
        "breakType": normalized_break_type,
        "sourceParaID": normalized_para_id,
        "paragraphAfterBreak": paragraph_after_break,
        "requestId": request_id,
    }
    if stopped:
        result["error"] = "stopped_by_user"
    elif frontend_error:
        result["error"] = str(frontend_error)
    elif frontend_result is None:
        result["warning"] = (
            "Frontend response timed out or is unavailable. Do not repeat insert_break because the break may already exist; "
            "use read_document to locate the paragraph after the break."
        )
    elif paragraph_after_break:
        if paragraph_after_break.get("pageStart") is not None:
            result["newPage"] = paragraph_after_break["pageStart"]
        result["meaning"] = (
            "paragraphAfterBreak identifies the paragraph immediately after the inserted break. "
            "Use paragraphAfterBreak.paraID as the insertion anchor for content that must continue after the break."
        )
    return result


def _create_document_impl() -> str:
    """请求前端创建并打开一个新的空白 DOCX 文档。"""
    request_id = str(uuid.uuid4())
    get_stream_writer()(
        {
            "type": "create_document",
            "requestId": request_id,
            "format": "docx",
            "content": "📄 正在创建新的空白 DOCX 文档",
        }
    )
    result = _wait_for_frontend_response(request_id)
    if not result:
        return "The editor has not confirmed the new blank DOCX. Verify the destination before writing."
    if result.get("success") is not True:
        return f"Failed to create a new blank DOCX document: {result.get('error') or 'unconfirmed'}"
    if result.get("requiresNewTaskPane"):
        return (
            "New blank DOCX opened in a separate Word window. This chat is attached to the original "
            "document. Continue from the new window's task pane before writing."
        )
    document_id = _parse_int_like(result.get("documentId"))
    if document_id is None or document_id == 0:
        return "New blank DOCX opened without a stable target ID. Verify the destination before writing."
    return f"New blank DOCX document created and opened (documentId={document_id})"


# endregion


# region 工厂函数：用 description 装配出 @tool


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


def build_search_document(description: str):
    """根据传入的 description 构造 search_document 工具实例。

    注意：工具名拼写为 search_document（历史遗留，与 LLM 提示一致，不修正）。
    """

    @tool(description=description)
    def search_document(query: DocumentQuery, docId: RequiredDocIdInput) -> str:
        """Search document content. Requests the frontend to search for matching content by text or style criteria.

        Args:
            query: The search query with filters.
            docId: Required document ID (int-like). Positive/negative are both allowed. 0 means current active document.
        """
        return _search_document_impl(query, docId)

    return search_document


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
        styles = _document_character_styles(runtime.state, docId) if runtime is not None else {}
        return _edit_document_impl(paraID, runs, docId, styles)

    return edit_document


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
    doc_id = _normalize_required_doc_id(docId)
    chat_id = _current_chat_id.get(None)
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required to adjust page margins."}

    request_id = str(uuid.uuid4())
    writer = get_stream_writer()
    writer(
        {
            "type": "adjust_document",
            "content": "📐 正在调整页边距",
            "docId": doc_id,
            "pageMarginsCm": pageMarginsCm.model_dump(exclude_none=True),
            "requestId": request_id,
        }
    )
    result = _wait_for_frontend_response(request_id)
    if result is None:
        return {
            "success": None,
            "requiresRead": True,
            "error": "Page margin update was not confirmed. Use list_document to check the actual margins.",
        }
    if result.get("type") == "stop" or result.get("error") == "stopped_by_user":
        return {"success": False, "error": "stopped_by_user"}
    return {key: result[key] for key in ("success", "docId", "pageMarginsCm", "error", "requiresRead") if key in result}


def _summary_source(messages: list) -> int | None:
    """Use the editor identity from the latest batch of reads in this user turn."""
    results = {}
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, ToolMessage) and message.name == "read_document":
            results[message.tool_call_id] = message
        if not isinstance(message, AIMessage):
            continue
        reads = [call for call in message.tool_calls if call["name"] == "read_document"]
        if not reads:
            continue
        sources = set()
        for call in reads:
            result = results.get(call["id"])
            if result is None or result.status == "error" or not result.content:
                return None
            try:
                data = json.loads(result.content)
            except (TypeError, ValueError):
                return None
            if not isinstance(data, dict) or data.get("success") is False or data.get("error"):
                return None
            doc_id = _read_result_document_id(result, data)
            requested_id = _parse_int_like(call["args"].get("docId"))
            if doc_id is None or requested_id not in (0, doc_id):
                return None
            sources.add(doc_id)
        return sources.pop() if len(sources) == 1 else None
    return None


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
    doc_id = _summary_source(runtime.state.get("messages", []))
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
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required"}
    request_id = str(uuid.uuid4())
    get_stream_writer()(
        {
            "type": "summary_document",
            "requestId": request_id,
            "docId": doc_id,
            "name": name,
            "instructions": instructions,
        }
    )
    response = _wait_for_frontend_response(request_id, timeout=120)
    if not response or not response.get("success"):
        return {"success": False, "error": (response or {}).get("error") or "The editor did not confirm the archive"}
    return {"success": True, "id": request_id, "instructionsPath": f"template/{request_id}/instructions.md"}


def _live_layout_request(kind, doc_id, **payload):
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required"}
    request_id = str(uuid.uuid4())
    get_stream_writer()({"type": kind, "requestId": request_id, "docId": _normalize_required_doc_id(doc_id), **payload})
    response = _wait_for_frontend_response(request_id, timeout=90)
    if not response or not response.get("success"):
        return {
            "success": False,
            "requiresRead": kind == "set_section_layout",
            "error": (response or {}).get("error") or "The editor did not confirm the operation",
        }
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
    return _live_layout_request(
        "set_section_layout", docId, settings=[s.model_dump(exclude_none=True) for s in settings]
    )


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
    source_id = _normalize_required_doc_id(sourceDocID)
    target_id = _normalize_required_doc_id(targetDocID)
    start_id = _normalize_para_id(start_paraID)
    end_id = _normalize_para_id(end_paraID)
    insert_id = _normalize_para_id(insertID)
    if not start_id or not end_id or insert_id is None:
        return {
            "success": False,
            "error": "Use source paragraph IDs for both endpoints and a target paragraph ID or 0 for insertID.",
        }
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return {"success": False, "error": "An active Word or WPS chat is required to copy a document range."}

    request_id = str(uuid.uuid4())
    writer = get_stream_writer()
    writer({"type": "status", "content": "📄 正在复制文档段落"})
    writer(
        {
            "type": "copy_document",
            "sourceDocID": source_id,
            "start_paraID": start_id,
            "end_paraID": end_id,
            "targetDocID": target_id,
            "insertID": insert_id,
            "requestId": request_id,
        }
    )
    response = _wait_for_frontend_response(request_id, timeout=120)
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
    inserted_doc_id = _parse_int_like(response.get("documentId"))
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
        "lastParagraph": _normalize_frontend_paragraph_location(response.get("lastParagraph")),
        "revisionCount": response.get("revisionCount", 0),
    }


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
    chat_id = _current_chat_id.get()
    if not chat_id or is_stop_requested(chat_id):
        return "An active Word or WPS chat is required to view document pages.", None

    request_id = uuid.uuid4()
    doc_id = _normalize_required_doc_id(docId)
    writer = get_stream_writer()
    writer({"type": "status", "content": f"🖼️ 正在检查渲染文档第 {page_start}–{page_end} 页"})
    writer(
        {
            "type": "view_document",
            "requestId": str(request_id),
            "docId": doc_id,
            "page_start": page_start,
            "page_end": page_end,
            "mode": mode,
        }
    )
    response = _wait_for_frontend_response(str(request_id), timeout=120)
    if not response or not response.get("success"):
        detail = (response or {}).get("error") or "The add-in did not confirm the render."
        return f"Unable to view document: {detail}", None

    rendered_id = _parse_int_like(response.get("documentId"))
    if rendered_id is None or (doc_id != 0 and rendered_id != doc_id):
        return "The editor did not confirm the requested document as the render source.", None
    images = view_images(request_id, page_start, page_end, mode)
    if not all(path.is_file() for _, path in images):
        return "The rendered page images are missing from the temporary directory.", None
    name = response.get("documentName") or "(unnamed)"
    result = [
        f"Rendered {name} (documentId={rendered_id}), pages {page_start}–{page_end}, at "
        f"{RENDER_DPI} DPI ({mode}). Saved PNG files:"
    ]
    result.extend(f"- {label}: {path.as_posix()}" for label, path in images)
    return "\n".join(result), {"images": [(label, path.as_posix()) for label, path in images]}


# endregion


__all__ = [
    "list_document",
    "build_read_document",
    "build_generate_document",
    "build_search_document",
    "build_delete_document",
    "build_edit_document",
    "build_insert_break",
    "adjust_document",
    "build_create_document",
    "copy_document",
    "view_document",
    # 内部实现也导出，便于子智能体或测试直接复用
    "_read_document_impl",
    "_generate_document_impl",
    "_search_document_impl",
    "_delete_document_impl",
    "_edit_document_impl",
    "_insert_break_impl",
    "_create_document_impl",
    "_compact_doc_json",
    "_order_document_blocks",
    "_ensure_image_payload_shape",
]
