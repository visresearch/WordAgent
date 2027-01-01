"""保留段落与表格的先后顺序，按模型输入上限精简文档内容。"""

import json

from app.core.logging import get_logger
from app.services.utils.identifiers import parse_int_like

logger = get_logger(__name__)

# 返回给 LLM 的文档 JSON 最大字符数（超过则进入精简模式）
MAX_DOC_JSON_CHARS = 100_000


def count_generated_blocks(document: dict) -> tuple[int, int, int]:
    """返回顶层段落、表格和图片数量，供生成回执和日志使用。"""
    blocks = document.get("paragraphs")
    if not isinstance(blocks, list):
        return 0, 0, 0
    paragraphs = tables = images = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if isinstance(block.get("tables"), list):
            tables += len(block["tables"])
        if isinstance(block.get("runs"), list):
            paragraphs += 1
            images += sum(
                1 for run in block["runs"] if isinstance(run, dict) and run.get("url") and run.get("text") is None
            )
    return paragraphs, tables, images


def order_document_blocks(doc_json: dict) -> dict:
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
        start = parse_int_like(table.get("paraIndex"))
        end = parse_int_like(table.get("endParaIndex"))
        if start is not None and start >= 0:
            table_ranges.append((start, end if end is not None and end >= start else start))

    for paragraph in paragraphs:
        if not isinstance(paragraph, dict):
            continue
        para_index = parse_int_like(paragraph.get("paraIndex"))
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
        para_index = parse_int_like(table.get("paraIndex"))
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


def compact_doc_json(doc_json: dict) -> str:
    """Compact document JSON while preserving the ordered paragraph/table block stream."""
    ordered_doc = order_document_blocks(doc_json)
    ordered_doc.pop("meta", None)
    full = json.dumps(ordered_doc, ensure_ascii=False)
    if len(full) <= MAX_DOC_JSON_CHARS:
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
                            "altTextTitle",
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
