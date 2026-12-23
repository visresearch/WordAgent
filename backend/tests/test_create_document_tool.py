import unittest
from unittest.mock import patch

from app.services.tools import callback, document_tools
from app.services.tools.document_tools import bridge
from app.services.tools.document_tools.manage import _create_document_impl, build_create_document


class CreateDocumentToolTests(unittest.TestCase):
    def test_emits_create_document_event(self):
        events = []
        with patch("app.services.tools.document_tools.bridge.get_stream_writer", return_value=events.append):
            result = _create_document_impl()

        self.assertIn("new blank DOCX", result)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "create_document")
        self.assertEqual(events[0]["format"], "docx")
        self.assertTrue(events[0]["requestId"])

    def test_tool_takes_no_parameters(self):
        tool = build_create_document("Create a document")
        schema = tool.args_schema.model_json_schema()
        self.assertEqual(schema.get("properties", {}), {})


def test_copy_document_passes_explicit_source_range_and_target_anchor(monkeypatch):
    events = []
    monkeypatch.setattr(bridge, "get_stream_writer", lambda: events.append)

    def finish_copy(request_id, timeout):
        assert events[-1] == {
            "type": "copy_document",
            "sourceDocID": -9,
            "start_paraID": 31,
            "end_paraID": 14,
            "targetDocID": 17,
            "insertID": 0,
            "requestId": request_id,
        }
        return {
            "success": True,
            "documentId": 17,
            "documentName": "Target.docx",
            "lastParagraph": {"paraID": 23, "paraIndex": 1},
            "revisionCount": 1,
        }

    monkeypatch.setattr(bridge, "wait_for_frontend_response", finish_copy)
    token = callback._current_chat_id.set("copy-range-test")
    try:
        result = document_tools.copy_document.invoke(
            {
                "sourceDocID": "-9",
                "start_paraID": 31,
                "end_paraID": 14,
                "targetDocID": 17,
                "insertID": 0,
            }
        )
    finally:
        callback._current_chat_id.reset(token)

    assert result["success"] is True
    assert result["targetDocID"] == 17
    assert result["lastParagraph"] == {"paraID": 23, "paraIndex": 1}
    assert list(document_tools.copy_document.args) == [
        "sourceDocID",
        "start_paraID",
        "end_paraID",
        "targetDocID",
        "insertID",
    ]


def test_copy_document_rejects_unconfirmed_target(monkeypatch):
    monkeypatch.setattr(bridge, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(
        bridge, "wait_for_frontend_response", lambda *args, **kwargs: {"success": True, "documentId": 10}
    )
    token = callback._current_chat_id.set("verify-copy-target")
    try:
        result = document_tools.copy_document.invoke(
            {
                "sourceDocID": 10,
                "start_paraID": 1,
                "end_paraID": 1,
                "targetDocID": 20,
                "insertID": 8,
            }
        )
    finally:
        callback._current_chat_id.reset(token)

    assert result["success"] is None
    assert result["requiresRead"] is True
