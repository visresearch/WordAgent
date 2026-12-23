"""从本轮工具历史中定位模板来源和文档字符样式。"""

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.services.documents.context import DocIdInput, normalize_doc_id
from app.services.utils.identifiers import parse_int_like


def _read_result_document_id(message: ToolMessage, data: dict) -> int | None:
    if isinstance(message.artifact, dict):
        actual = parse_int_like(message.artifact.get("documentId"))
        if actual is not None:
            return actual
    # Older checkpoint histories stored this in the model-facing JSON.
    legacy = data.get("meta")
    return parse_int_like(legacy.get("documentId")) if isinstance(legacy, dict) else None


def document_character_styles(state: dict, doc_id: DocIdInput) -> dict:
    """Look up the latest style dictionary for this document in the tool's state."""
    meta = (state.get("request_context") or {}).get("document_meta") or []
    if isinstance(meta, dict):
        meta = [meta]
    active_id = normalize_doc_id(meta[0].get("documentId")) if meta else 0
    messages = state.get("messages", [])
    turn_start = max((index for index, message in enumerate(messages) if isinstance(message, HumanMessage)), default=0)
    for message in reversed(messages[turn_start:]):
        if isinstance(message, ToolMessage) and message.name == "list_document" and message.status != "error":
            try:
                listing = json.loads(message.content) if isinstance(message.content, str) else message.content
            except (TypeError, ValueError):
                continue
            if isinstance(listing, dict) and listing.get("success"):
                active_id = parse_int_like(listing.get("activeDocumentId")) or 0
                break
    target_id = normalize_doc_id(doc_id) or active_id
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
        previous_id = normalize_doc_id(call.get("args", {}).get("docId"))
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


def summary_source(messages: list) -> int | None:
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
            requested_id = parse_int_like(call["args"].get("docId"))
            if doc_id is None or requested_id not in (0, doc_id):
                return None
            sources.add(doc_id)
        return sources.pop() if len(sources) == 1 else None
    return None
