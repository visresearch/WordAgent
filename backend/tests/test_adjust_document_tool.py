import json

import pytest
from pydantic import ValidationError

from app.services.agent.tools import AGENT_BASE_TOOLS, ASK_BASE_TOOLS, adjust_document
from app.services.documents import content
from app.services.tools import callback
from app.services.tools.document_tools import bridge


def test_adjust_document_waits_for_its_correlated_response(monkeypatch):
    events = []
    margins = {"top": 2.5, "bottom": 2.5, "left": 3, "right": 2}

    def wait_for_response(request_id):
        assert request_id == events[0]["requestId"]
        assert events[0]["type"] == "adjust_document"
        assert events[0]["docId"] == 42
        assert events[0]["pageMarginsCm"] == {"left": 3}
        return {"type": "adjust_document_response", "success": True, "docId": 42, "pageMarginsCm": margins}

    monkeypatch.setattr(bridge, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(bridge, "wait_for_frontend_response", wait_for_response)
    token = callback._current_chat_id.set("page-margins-test")
    try:
        result = adjust_document.invoke({"docId": "42", "pageMarginsCm": {"left": 3}})
    finally:
        callback._current_chat_id.reset(token)
    assert result == {"success": True, "docId": 42, "pageMarginsCm": margins}
    assert adjust_document in AGENT_BASE_TOOLS
    assert adjust_document not in ASK_BASE_TOOLS


@pytest.mark.parametrize("margins", [{}, {"top": -1}, {"left": "3"}, {"left": float("inf")}, {"inside": 2}])
def test_invalid_page_margins_are_rejected_before_dispatch(margins):
    with pytest.raises(ValidationError):
        adjust_document.invoke({"docId": 0, "pageMarginsCm": margins})


def test_compact_document_excludes_metadata(monkeypatch):
    monkeypatch.setattr(content, "MAX_DOC_JSON_CHARS", 1)
    meta = {"pageMarginsCm": {"top": 2.5, "bottom": 2.5, "left": None, "right": 2}}
    result = json.loads(content.compact_doc_json({"paragraphs": [], "meta": meta}))
    assert result["_compacted"] is True
    assert "meta" not in result
