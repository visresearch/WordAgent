"""Agent 流式协议编码与日志摘要。"""

import json
from typing import Any

from app.services.documents.content import count_generated_blocks


def encode_event(event: dict, *, channel: str = "data") -> str:
    return f"{channel}: {json.dumps(event, ensure_ascii=False)}\n\n"


def summarize_custom_event(chunk: Any) -> str:
    """Return a compact log line for stream_writer custom events."""
    if not isinstance(chunk, dict):
        text = str(chunk)
        return text if len(text) <= 300 else text[:300] + "..."

    event_type = chunk.get("type", "?")
    parts = [f"type={event_type}"]

    tool_name = chunk.get("toolName")
    if tool_name:
        parts.append(f"tool={tool_name}")

    if event_type == "json":
        content = chunk.get("content")
        if isinstance(content, dict):
            styles = content.get("styles")
            paragraphs, table_count, images = count_generated_blocks(content)
            parts.append(f"paragraphs={paragraphs}")
            parts.append(f"tables={table_count}")
            parts.append(f"images={images}")
            parts.append(f"styles={len(styles) if isinstance(styles, dict) else 0}")
            if "insertParaID" in content:
                parts.append(f"insertParaID={content.get('insertParaID')}")
            if "docId" in content:
                parts.append(f"docId={content.get('docId')}")
    elif event_type in {"mcp_tool_call", "tool_call"}:
        args = chunk.get("args")
        if isinstance(args, dict):
            parts.append(f"args={list(args.keys())}")
    elif event_type in {"mcp_tool_result", "tool_result"}:
        parts.append(f"length={chunk.get('outputLength', 0)}")
        parts.append(f"truncated={bool(chunk.get('truncated'))}")
        if chunk.get("isError"):
            parts.append("error=true")
    elif event_type in {
        "list_document",
        "list_document_complete",
        "read_document",
        "read_complete",
        "search_document",
        "query_complete",
        "delete_document",
        "edit_document",
        "edit_complete",
        "insert_break",
        "adjust_document",
        "create_document",
        "generate_complete",
    }:
        content = chunk.get("content")
        if content:
            parts.append(str(content))
        for key in (
            "docId",
            "insertParaID",
            "paraID",
            "breakType",
            "startParaIndex",
            "endParaIndex",
            "startParaID",
            "endParaID",
        ):
            if key in chunk and chunk.get(key) is not None:
                parts.append(f"{key}={chunk.get(key)}")
    else:
        keys = sorted(str(k) for k in chunk)
        parts.append(f"keys={keys}")

    return " ".join(parts)
