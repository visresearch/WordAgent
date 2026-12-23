import asyncio
import json
import threading
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.api.routes import chat
from app.services.agent import agent
from app.services.tools import callback


def turn(**overrides):
    return {
        "type": "chat",
        "chatId": str(uuid.uuid4()),
        "sessionId": str(uuid.uuid4()),
        "windowId": str(uuid.uuid4()),
        "message": "work",
        **overrides,
    }


def reply(request, **fields):
    return {"chatId": request["chatId"], "sessionId": request["sessionId"], **fields}


def receive_done(socket):
    events = []
    while True:
        event = socket.receive_json()
        events.append(event)
        if event["type"] == "done":
            return events


@pytest.fixture
def server(monkeypatch):
    persisted = []

    async def stream(**kwargs):
        # Identical request IDs across two chats must still route independently.
        event_type = "list_document" if kwargs["message"] == "list documents" else "edit_document"
        yield f"data: {json.dumps({'type': event_type, 'requestId': 'same-tool-call'})}\n\n"
        result = await callback.wait_for_tool_response(kwargs["chat_id"], "same-tool-call", timeout=3)
        if event_type == "list_document":
            completion = {
                "type": "list_document_complete",
                "requestId": "same-tool-call",
                "success": result.get("success"),
                "content": "Document list complete",
            }
            yield f"data: {json.dumps(completion)}\n\n"
        yield f"data: {json.dumps({'type': 'text', 'content': result.get('error') or result['content']})}\n\n"
        yield "data: [DONE]\n\n"

    async def persist(**kwargs):
        persisted.append(kwargs)

    monkeypatch.setattr(chat, "single_agent_stream", stream)
    monkeypatch.setattr(chat, "_persist_chat_turn", persist)
    monkeypatch.setattr(chat, "record_token_usage", AsyncMock())
    monkeypatch.setattr(chat, "_extract_long_term_memory_sync", lambda *args: None)
    app = FastAPI()
    app.include_router(chat.router, prefix="/api/chat")
    app.state.checkpointer = SimpleNamespace(aget_tuple=AsyncMock(return_value=None))
    app.state.memory_tasks = set()
    with TestClient(app) as client:
        yield client, persisted
    assert not chat._active_chats
    assert not chat._active_sessions
    assert not chat._active_windows


def test_two_windows_stream_and_route_tool_results_independently(server):
    client, persisted = server
    a, b = turn(), turn()
    with client.websocket_connect("/api/chat/ws") as wa, client.websocket_connect("/api/chat/ws") as wb:
        wa.send_json(a)
        assert wa.receive_json()["chatId"] == a["chatId"]
        wb.send_json(b)
        assert wb.receive_json()["chatId"] == b["chatId"]  # A is still waiting.
        wb.send_json(reply(b, type="edit_document_response", requestId="same-tool-call", content="B only"))
        assert receive_done(wb)[0]["content"] == "B only"
        assert [row["session_id"] for row in persisted] == [b["sessionId"]]
        # Cross-chat tool replies and stop commands cannot terminate A.
        wa.send_json(reply(b, type="stop"))
        wa.send_json(reply(b, type="edit_document_response", requestId="same-tool-call", content="wrong"))
        wa.send_json(reply(a, type="edit_document_response", requestId="same-tool-call", content="A only"))
        assert receive_done(wa)[0]["content"] == "A only"
    assert [(row["session_id"], row["assistant_content"]) for row in persisted] == [
        (b["sessionId"], "B only"),
        (a["sessionId"], "A only"),
    ]


def test_parallel_mcp_results_saved_with_their_own_arguments(server, monkeypatch):
    client, persisted = server

    async def stream(**kwargs):
        for key in ("a", "b", "c"):
            call = {"type": "mcp_tool_call", "toolName": "search", "toolCallId": key, "args": {"query": key}}
            yield f"data: {json.dumps(call)}\n\n"
        for key in ("b", "a", "c"):
            result = {
                "type": "mcp_tool_result",
                "toolName": "search",
                "toolCallId": key,
                "outputPreview": key,
                "isError": key == "b",
            }
            yield f"data: {json.dumps(result)}\n\n"
        yield 'data: {"type":"text","content":"done"}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(chat, "single_agent_stream", stream)
    with client.websocket_connect("/api/chat/ws") as socket:
        socket.send_json(turn())
        events = receive_done(socket)
    assert [e["toolCallId"] for e in events if e["type"] == "mcp_tool_result"] == ["b", "a", "c"]
    parts = [part for part in persisted[0]["content_parts"] if part["type"] == "mcp"]
    assert [(json.loads(p["argsText"])["query"], p["outputText"], p["isError"]) for p in parts] == [
        ("a", "a", False),
        ("b", "b", True),
        ("c", "c", False),
    ]


def test_list_document_response_is_routed_to_its_waiting_chat(server):
    client, persisted = server
    request = turn(message="list documents")
    with client.websocket_connect("/api/chat/ws") as socket:
        socket.send_json(request)
        assert socket.receive_json()["type"] == "list_document"
        socket.send_json(
            reply(
                request,
                type="list_document_response",
                requestId="same-tool-call",
                content="updated documents",
                success=True,
                documents=[{"documentId": -42}],
            )
        )
        events = receive_done(socket)
        assert events[0]["type"] == "list_document_complete"
        assert events[1]["content"] == "updated documents"
    statuses = [part for part in persisted[0]["content_parts"] if part["type"] == "status"]
    assert len(statuses) == 1
    assert statuses[0]["content"] == "Document list complete"
    assert statuses[0]["loading"] is False


@pytest.mark.parametrize("legacy_meta", [None, [{"documentId": -42}]])
def test_legacy_addin_receives_immediate_list_document_error(server, legacy_meta):
    client, _ = server
    request = turn(message="list documents", documentMeta=legacy_meta)
    with client.websocket_connect("/api/chat/ws") as socket:
        socket.send_json(request)
        # A stale client never receives a tool it cannot service and sends no reply.
        events = receive_done(socket)
        assert [event["type"] for event in events] == ["status", "text", "done"]
        assert "不支持 list_document" in events[0]["content"]
        assert "完全退出 WPS" in events[1]["content"]


@pytest.mark.parametrize("disconnect", [False, True])
def test_stopping_one_window_does_not_cancel_another(server, disconnect):
    client, _ = server
    a, b = turn(), turn()
    with client.websocket_connect("/api/chat/ws") as wb:
        with client.websocket_connect("/api/chat/ws") as wa:
            wa.send_json(a)
            wa.receive_json()
            wb.send_json(b)
            wb.receive_json()
            if not disconnect:
                wa.send_json(reply(a, type="stop"))
                assert receive_done(wa)[-1]["chatId"] == a["chatId"]
        wb.send_json(reply(b, type="edit_document_response", requestId="same-tool-call", content="still running"))
        assert receive_done(wb)[0]["content"] == "still running"


@pytest.mark.parametrize("conflict", ["window", "session", "connection"])
def test_duplicate_turn_is_rejected_without_canceling_original(server, conflict):
    client, _ = server
    a = turn()
    b = turn(**({"windowId": a["windowId"]} if conflict != "session" else {"sessionId": a["sessionId"]}))
    with client.websocket_connect("/api/chat/ws") as wa, client.websocket_connect("/api/chat/ws") as wb:
        wa.send_json(a)
        wa.receive_json()
        other = wa if conflict == "connection" else wb
        other.send_json(b)
        events = receive_done(other)
        assert events[0]["type"] == "error"
        assert events[0]["chatId"] == b["chatId"]
        wa.send_json(reply(a, type="stop"))
        receive_done(wa)
        # The same window can use a different session after cancellation.
        c = turn(windowId=a["windowId"])
        wa.send_json(c)
        assert wa.receive_json()["chatId"] == c["chatId"]
        wa.send_json(reply(a, type="stop"))  # Late stop for the previous turn.
        wa.send_json(reply(c, type="edit_document_response", requestId="same-tool-call", content="new turn"))
        assert receive_done(wa)[0]["content"] == "new turn"


def test_native_async_graphs_and_sync_tools_keep_context_and_checkpoints_isolated(tmp_path, monkeypatch):
    entered = set()
    tool_contexts = []

    class Model(BaseChatModel):
        @property
        def _llm_type(self):
            return "concurrency-test"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, *args, **kwargs):
            raise AssertionError("The agent must use the asynchronous model path")

        async def _agenerate(self, messages, **kwargs):
            chat_id = callback._current_chat_id.get()
            entered.add(chat_id)
            # Neither request may finish before both models are executing.
            async with asyncio.timeout(3):
                while len(entered) < 2:
                    await asyncio.sleep(0.01)
            if messages[-1].type == "tool":
                response = AIMessage(content=f"finished:{chat_id}")
            else:
                response = AIMessage(content="", tool_calls=[{"name": "identify", "args": {}, "id": "identify-1"}])
            return ChatResult(generations=[ChatGeneration(message=response)])

    @tool
    def identify() -> str:
        """Return this tool's request context from its worker thread."""
        context = (callback._current_chat_id.get(), callback._current_request_context.get())
        tool_contexts.append(context)
        return context[0]

    monkeypatch.setattr(agent, "resolve_model", lambda *args: "fake")
    monkeypatch.setattr(agent, "init_chat_model_with_reasoning", lambda *args, **kwargs: Model())
    monkeypatch.setattr(agent, "load_mcp_tools", AsyncMock(return_value=([], [], [])))
    monkeypatch.setattr(agent, "get_base_tools_for_mode", lambda mode: [identify])
    monkeypatch.setattr(agent, "build_skills_prompt", lambda: "")
    from app.services import memory
    from app.services.llm import client as llm_client

    monkeypatch.setattr(memory, "is_long_term_memory_enabled", lambda: False)
    monkeypatch.setattr(llm_client, "get_custom_prompt", lambda: "")

    async def run():
        async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "concurrent.db")) as saver:

            async def collect(name):
                return "".join(
                    [
                        part
                        async for part in agent.process_writing_request_stream(
                            message=name,
                            model="fake",
                            chat_id=name,
                            session_id=name,
                            checkpointer=saver,
                            document_meta={"documentId": 1 if name == "a" else 2, "documentName": name},
                        )
                    ]
                )

            a, b = await asyncio.gather(collect("a"), collect("b"))
            assert "finished:a" in a and "finished:b" not in a
            assert "finished:b" in b and "finished:a" not in b
            for name in ("a", "b"):
                checkpoint = await saver.aget_tuple(memory.build_thread_config(name))
                assert checkpoint.checkpoint["channel_values"]["messages"][-1].content == f"finished:{name}"

    asyncio.run(run())
    assert {name: ctx["document_meta"]["documentName"] for name, ctx in tool_contexts} == {"a": "a", "b": "b"}


def test_python_tool_namespaces_are_not_shared_between_requests():
    from app.services.agent.tools import get_base_tools_for_mode

    first = next(tool for tool in get_base_tools_for_mode("agent") if tool.name == "Python_REPL")
    second = next(tool for tool in get_base_tools_for_mode("agent") if tool.name == "Python_REPL")
    try:
        first.invoke({"query": "owner = 'first'"})
        second.invoke({"query": "owner = 'second'"})
        assert first.invoke({"query": "print(owner)"}) == "first\n"
        assert second.invoke({"query": "print(owner)"}) == "second\n"
    finally:
        first.close()
        second.close()


def test_cancel_waits_for_native_async_stream_cleanup(monkeypatch):
    thinking_received, closed = asyncio.Event(), []

    class Graph:
        async def astream(self, **kwargs):
            try:
                yield "messages", (
                    AIMessageChunk(content="", additional_kwargs={"reasoning_content": "Still thinking"}),
                    {"langgraph_node": "model"},
                )
                await asyncio.Event().wait()
            finally:
                closed.append(True)

    monkeypatch.setattr(agent, "resolve_model", lambda *args: "fake")
    monkeypatch.setattr(agent, "init_chat_model_with_reasoning", lambda *args, **kwargs: object())
    monkeypatch.setattr(agent, "load_mcp_tools", AsyncMock(return_value=([], [], [])))
    monkeypatch.setattr(agent, "get_base_tools_for_mode", lambda mode: [])
    monkeypatch.setattr(agent, "build_skills_prompt", lambda: "")
    monkeypatch.setattr(agent, "build_agent_middleware", lambda **kwargs: [])
    monkeypatch.setattr(agent, "create_agent", lambda **kwargs: Graph())
    from app.services import memory

    monkeypatch.setattr(memory, "is_long_term_memory_enabled", lambda: False)

    async def collect():
        async for chunk in agent.process_writing_request_stream(message="cancel", chat_id="cancel-test"):
            if chunk.startswith("data: ") and json.loads(chunk[6:]).get("type") == "thinking":
                thinking_received.set()

    async def run():
        task = asyncio.create_task(collect())
        await asyncio.wait_for(thinking_received.wait(), timeout=3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed == [True]
        assert "cancel-test" not in callback._stop_events
        assert not [t for t in asyncio.all_tasks() if t.get_name() == "agent:cancel-test"]
        callback.cleanup_tool_request("cancel-test")

    asyncio.run(run())


def test_canceled_worker_keeps_its_stop_signal_after_turn_registry_cleanup():
    async def run():
        name = "retired-turn"
        event = threading.Event()
        callback.create_tool_request(name)
        callback.register_stop_event(name, event)
        chat_token = callback._current_chat_id.set(name)
        event_token = callback._current_stop_event.set(event)
        try:
            callback.request_stop(name)
            callback.cleanup_tool_request(name)
            callback.unregister_stop_event(name, event)
            assert name not in callback._stop_requested_sessions
            assert callback.is_stop_requested(name)
            await callback.submit_tool_response(name, {"requestId": "late"})
            assert name not in callback._pending_tool_response_backlog
        finally:
            callback._current_chat_id.reset(chat_token)
            callback._current_stop_event.reset(event_token)

    asyncio.run(run())


def test_stop_after_reasoning_before_first_answer_releases_session(server, monkeypatch):
    client, _ = server
    first = turn()
    second = turn(sessionId=first["sessionId"], windowId=first["windowId"])
    closed = threading.Event()

    async def reasoning_stream(**kwargs):
        if kwargs["chat_id"] == first["chatId"]:
            try:
                yield 'data: {"type":"thinking","content":"Reasoning delta"}\n\n'
                await asyncio.Event().wait()
            finally:
                closed.set()
        else:
            yield 'data: {"type":"text","content":"Second answer"}\n\n'

    monkeypatch.setattr(chat, "single_agent_stream", reasoning_stream)
    with client.websocket_connect("/api/chat/ws") as socket:
        socket.send_json(first)
        assert socket.receive_json()["type"] == "thinking"
        socket.send_json(reply(first, type="stop"))
        socket.send_json(second)
        assert socket.receive_json() == reply(first, type="done")
        assert closed.is_set()
        assert [event["type"] for event in receive_done(socket)] == ["text", "done"]


def test_read_error_replaces_pending_read_in_saved_history(server, monkeypatch):
    client, persisted = server

    async def stream(**kwargs):
        for kind, content in [("read_document", "Reading"), ("read_complete", "Document closed")]:
            event = {"type": kind, "requestId": "r", "content": content}
            yield f"data: {json.dumps(event)}\n\n"

    monkeypatch.setattr(chat, "single_agent_stream", stream)
    with client.websocket_connect("/api/chat/ws") as socket:
        socket.send_json(turn())
        receive_done(socket)
    assert [part["content"] for part in persisted[0]["content_parts"]] == ["Document closed"]
