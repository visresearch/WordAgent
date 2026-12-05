import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.services.agent.tools import AGENT_BASE_TOOLS, ASK_BASE_TOOLS, list_document, read_document
from app.services.tools import document_tools


def test_list_document_fetches_fresh_metadata_on_each_call(monkeypatch):
    events = []
    margins = {"top": 2.5, "bottom": 2.5, "left": 3, "right": 2}
    first = {
        "documentId": -31,
        "documentName": "report.docx",
        "totalParas": 240,
        "pageCount": 23,
        "isReadOnly": False,
        "isEmpty": False,
        "pageMarginsCm": margins,
    }
    second = {
        "documentId": 82,
        "documentName": "new.docx",
        "totalParas": 1,
        "pageCount": 1,
        "isReadOnly": False,
        "isEmpty": True,
        "pageMarginsCm": margins,
    }
    responses = iter(
        [
            {"activeDocumentId": -31, "documents": [first]},
            {"activeDocumentId": 82, "documents": [second, {**first, "pageCount": 24}]},
            {"activeDocumentId": None, "documents": []},
        ]
    )

    def wait(request_id):
        assert events[-1]["requestId"] == request_id
        assert events[-1]["type"] == "list_document"
        return next(responses)

    monkeypatch.setattr(document_tools, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(document_tools, "_wait_for_frontend_response", wait)
    assert list_document.invoke({}) == {
        "success": True,
        "count": 1,
        "activeDocumentId": -31,
        "documents": [first],
    }
    update = list_document.invoke({})
    assert update["count"] == 2
    assert update["activeDocumentId"] == 82
    assert update["documents"] == [second, {**first, "pageCount": 24}]
    assert list_document.invoke({}) == {
        "success": True,
        "count": 0,
        "activeDocumentId": None,
        "documents": [],
    }
    assert len({event["requestId"] for event in events}) == 3
    assert [event["type"] for event in events] == ["list_document", "list_document_complete"] * 3
    assert [event["count"] for event in events if event["type"] == "list_document_complete"] == [1, 2, 0]
    for start, completion in zip(events[::2], events[1::2], strict=True):
        assert start["requestId"] == completion["requestId"]
        assert completion["success"] is True
        assert start["content"].startswith("📋 ")
        assert completion["content"].startswith("✅ ")
    assert list_document in AGENT_BASE_TOOLS and list_document in ASK_BASE_TOOLS


def test_read_document_keeps_identity_internal_and_strips_old_metadata(monkeypatch):
    events = []
    body = {"paragraphs": [{"paraID": -5, "runs": [{"text": "text"}]}]}
    monkeypatch.setattr(document_tools, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(
        document_tools,
        "_wait_for_frontend_response",
        lambda _: {
            "documentId": -31,
            "documentJson": {**body, "meta": {"documentId": -31, "pageMarginsCm": {"left": 3}}},
        },
    )
    request = {"name": "read_document", "args": {"docId": 0}, "id": "read1", "type": "tool_call"}
    result = read_document.invoke(request)
    assert json.loads(result.content) == body
    assert result.artifact == {"documentId": -31}
    assert document_tools._summary_source([AIMessage(content="", tool_calls=[request]), result]) == -31


def test_list_document_does_not_reuse_previous_state_on_failure(monkeypatch):
    events = []
    monkeypatch.setattr(document_tools, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(document_tools, "_wait_for_frontend_response", lambda _: None)
    assert list_document.invoke({})["success"] is False
    assert events[-1]["type"] == "list_document_complete"
    assert events[-1]["success"] is False
    assert events[-1]["requestId"] == events[0]["requestId"]
    assert events[-1]["content"].startswith("⚠️ ")


def test_style_lookup_keeps_pane_relative_read_identity_within_its_turn():
    request = AIMessage(content="", tool_calls=[{"name": "read_document", "args": {"docId": 0}, "id": "r"}])
    styles = {"c1": {"bold": True}}
    result = ToolMessage(
        name="read_document", tool_call_id="r", content=json.dumps({"styles": styles}), artifact={"documentId": 0}
    )
    assert document_tools._document_character_styles({"messages": [request, result]}, 0) == styles
    assert (
        document_tools._document_character_styles(
            {"messages": [request, result, HumanMessage(content="another document")]}, 0
        )
        == {}
    )
