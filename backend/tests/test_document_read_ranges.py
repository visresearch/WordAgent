import pytest

from app.services.agent.tools import read_document
from app.services.documents import content
from app.services.tools import callback
from app.services.tools.document_tools import bridge


@pytest.mark.parametrize(
    ("range_args", "expected_range"),
    [
        ({"startParaIndex": 0, "endParaIndex": -1}, (0, -1, None, None)),
        ({"startParaIndex": 0, "endParaIndex": 0}, (0, 0, None, None)),
        ({"startParaIndex": 3, "endParaIndex": -1}, (3, -1, None, None)),
        ({"startParaIndex": 3}, (3, 3, None, None)),
        ({}, (0, 0, None, None)),
        ({"startParaID": -123}, (None, None, -123, -123)),
    ],
)
def test_read_range_is_preserved_in_frontend_request(monkeypatch, range_args, expected_range) -> None:
    events = []
    monkeypatch.setattr(bridge, "get_stream_writer", lambda: events.append)
    token = callback._current_chat_id.set(None)
    try:
        read_document.invoke({"docId": 0, "mode": "lightweight", **range_args})
    finally:
        callback._current_chat_id.reset(token)

    request = next(event for event in events if event["type"] == "read_document")
    assert (
        tuple(request[key] for key in ("startParaIndex", "endParaIndex", "startParaID", "endParaID")) == expected_range
    )
    assert request["mode"] == "lightweight"


@pytest.mark.parametrize(
    ("response", "success"),
    [
        (None, False),
        ({"success": False, "error": "Document closed"}, False),
        ({"documentJson": {}}, False),
        ({"success": True, "documentJson": {"paragraphs": [{"runs": None}]}}, False),
        ({"success": True, "documentJson": {"paragraphs": []}}, True),
    ],
)
def test_read_returns_one_correlated_completion(monkeypatch, response, success):
    events = []
    monkeypatch.setattr(bridge, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(bridge, "wait_for_frontend_response", lambda _: response)
    monkeypatch.setattr(content, "MAX_DOC_JSON_CHARS", 0)
    read_document.invoke({"docId": 0, "mode": "lightweight"})
    start, end = events
    assert start["type"] == "read_document"
    assert end["type"] == "read_complete"
    assert end["requestId"] == start["requestId"]
    assert end["success"] is success
