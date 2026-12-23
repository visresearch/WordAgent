import asyncio
import json

import httpx
import pytest
from langchain.agents.middleware import ModelRequest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import tool
from langchain_openai.chat_models.base import OpenAIStreamServerError

from app.services.agent import agent
from app.services.middleware import model_stream_retry
from app.services.middleware.model_stream_retry import ModelStreamRetryMiddleware

DISCONNECT = "stream error: stream disconnected before completion: stream closed before response.completed"


def _request():
    return ModelRequest(
        model=FakeMessagesListChatModel(responses=[AIMessage(content="done")]),
        messages=[
            HumanMessage(content="Continue the task"),
            ToolMessage(content='{"success":true}', tool_call_id="already-written", name="generate_document"),
        ],
    )


@pytest.mark.parametrize("use_async", [False, True])
def test_retries_same_model_request_only_once(monkeypatch, use_async):
    request = _request()
    middleware = ModelStreamRetryMiddleware(max_retries=1, retry_delay=0)
    events = []
    attempts = []
    monkeypatch.setattr(model_stream_retry, "get_stream_writer", lambda: events.append)

    def handler(candidate):
        attempts.append(candidate)
        if len(attempts) == 1:
            raise RuntimeError(DISCONNECT)
        return AIMessage(content="recovered")

    async def ahandler(candidate):
        return handler(candidate)

    result = (
        asyncio.run(middleware.awrap_model_call(request, ahandler))
        if use_async
        else middleware.wrap_model_call(request, handler)
    )
    assert result.content == "recovered"
    assert attempts[0] is request and attempts[1] is request
    assert request.messages[-1].tool_call_id == "already-written"
    assert events[0]["modelRetry"] is True
    assert events[0]["attempt"] == 1
    assert events[1]["content"].startswith("✅ ")


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("invalid API key"),
        RuntimeError("Error code: 402 - Insufficient Balance"),
        RuntimeError("maximum context length exceeded"),
        RuntimeError("rate limit exceeded"),
        ValueError("invalid tool call"),
    ],
)
def test_nontransient_model_errors_are_not_retried(error):
    attempts = []
    middleware = ModelStreamRetryMiddleware(max_retries=2, retry_delay=0)

    async def handler(candidate):
        attempts.append(candidate)
        raise error

    with pytest.raises(type(error), match=str(error)):
        asyncio.run(middleware.awrap_model_call(_request(), handler))
    assert len(attempts) == 1


def test_retry_exhaustion_does_not_restart_agent():
    attempts = []
    middleware = ModelStreamRetryMiddleware(max_retries=1, retry_delay=0)

    async def handler(candidate):
        attempts.append(candidate)
        raise RuntimeError(DISCONNECT)

    with pytest.raises(RuntimeError, match="stream disconnected"):
        asyncio.run(middleware.awrap_model_call(_request(), handler))
    assert len(attempts) == 2


def test_actual_openai_response_stream_error_is_retryable():
    exc = OpenAIStreamServerError(DISCONNECT, request=httpx.Request("POST", "https://example.invalid"), body=None)
    assert model_stream_retry.is_transient_model_error(exc)


def test_cancelled_model_call_is_not_retried():
    attempts = []
    middleware = ModelStreamRetryMiddleware(max_retries=1, retry_delay=0)

    async def handler(candidate):
        attempts.append(candidate)
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(middleware.awrap_model_call(_request(), handler))
    assert len(attempts) == 1


def test_user_stop_during_backoff_cancels_retry(monkeypatch):
    middleware = ModelStreamRetryMiddleware(max_retries=1, retry_delay=0)
    attempts = []
    stopped = False
    monkeypatch.setattr(model_stream_retry, "_stopped", lambda: stopped)

    async def handler(candidate):
        attempts.append(candidate)
        raise ConnectionError("connection reset")

    async def sleep(_delay):
        nonlocal stopped
        stopped = True

    monkeypatch.setattr(model_stream_retry.asyncio, "sleep", sleep)
    with pytest.raises(ConnectionError):
        asyncio.run(middleware.awrap_model_call(_request(), handler))
    assert len(attempts) == 1


@pytest.mark.parametrize("retry_succeeds", [True, False])
def test_agent_stream_retry_preserves_applied_tool_and_discards_partial_answer(monkeypatch, retry_succeeds):
    calls = []
    model_inputs = []

    @tool
    def apply_once(value: str) -> str:
        """Apply a document change and return the confirmed result."""
        calls.append(value)
        return "confirmed mutation"

    class StreamingModel(BaseChatModel):
        @property
        def _llm_type(self):
            return "stream-retry-test"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise AssertionError("The graph should use the async streaming path")

        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            model_inputs.append(messages)
            if len(model_inputs) == 1:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {
                                "name": "apply_once",
                                "args": '{"value":"write"}',
                                "id": "write-1",
                                "index": 0,
                                "type": "tool_call_chunk",
                            }
                        ],
                    )
                )
                return
            if len(model_inputs) == 2:
                yield ChatGenerationChunk(message=AIMessageChunk(content="abandoned partial answer"))
                raise RuntimeError(DISCONNECT)
            if not retry_succeeds:
                yield ChatGenerationChunk(message=AIMessageChunk(content="another abandoned partial answer"))
                raise RuntimeError(DISCONNECT)
            yield ChatGenerationChunk(message=AIMessageChunk(content="final "))
            yield ChatGenerationChunk(message=AIMessageChunk(content="answer"))

    model = StreamingModel()

    async def load_mcp_tools():
        return [], [], []

    monkeypatch.setattr(agent, "resolve_model", lambda *_: "test-model")
    monkeypatch.setattr(agent, "init_chat_model_with_reasoning", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(agent, "load_mcp_tools", load_mcp_tools)
    monkeypatch.setattr(agent, "get_base_tools_for_mode", lambda _: [apply_once])
    monkeypatch.setattr(agent, "build_skills_prompt", lambda: "")
    build_middleware = agent.build_agent_middleware

    def build(**kwargs):
        middlewares = build_middleware(**kwargs)
        retry = next(item for item in middlewares if isinstance(item, ModelStreamRetryMiddleware))
        retry.max_retries = 1
        retry.retry_delay = 0
        return middlewares

    monkeypatch.setattr(agent, "build_agent_middleware", build)
    from app.services import memory
    from app.services.llm import client as llm_client

    monkeypatch.setattr(memory, "is_long_term_memory_enabled", lambda: False)
    monkeypatch.setattr(llm_client, "get_custom_prompt", lambda: "")

    async def collect():
        return [
            item async for item in agent.process_writing_request_stream(message="Apply one change", model="test-model")
        ]

    output = asyncio.run(collect())
    events = [json.loads(item[6:]) for item in output if item.startswith("data: {")]
    assert calls == ["write"]
    assert len(model_inputs) == 3
    for messages in model_inputs[1:]:
        assert [m.content for m in messages if isinstance(m, ToolMessage)] == ["confirmed mutation"]
    assert [event["content"] for event in events if event["type"] == "text"] == (
        ["final answer"] if retry_succeeds else []
    )
    assert len([event for event in events if event.get("modelRetry")]) == 1
    assert any(event["type"] == "error" for event in events) == (not retry_succeeds)
    assert "abandoned partial answer" not in "".join(output)
    assert "data: [DONE]\n\n" in output
