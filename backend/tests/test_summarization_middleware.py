import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage

from app.services.agent.prompts import get_compaction_summary_prompt, get_summarization_middleware_prompt
from app.services.llm.tokens import latest_input_tokens
from app.services.middleware import NotifyingSummarizationMiddleware
from app.services.middleware import notifying_summarization as middleware_module


def test_compaction_prompt_contains_required_durable_state_fields() -> None:
    prompt = get_compaction_summary_prompt()
    required_fields = (
        "### User Goal",
        "### Constraints",
        "### Confirmed Decisions",
        "### Verified Facts",
        "### Completed Actions",
        "### Unresolved Issues",
        "### Next Action",
        "### Required Identifiers",
    )

    for field in required_fields:
        assert field in prompt

    assert "Do not include hidden reasoning" in prompt
    assert "never exceed 4,000 tokens" in prompt


def test_middleware_prompt_uses_official_messages_placeholder() -> None:
    prompt = get_summarization_middleware_prompt()

    assert "{messages}" in prompt
    assert "{history_text}" not in prompt
    assert "{current_task}" not in prompt
    assert "## Durable Task State" in prompt


def _notifying_middleware() -> NotifyingSummarizationMiddleware:
    model = FakeMessagesListChatModel(responses=[AIMessage(content="压缩摘要")])
    return NotifyingSummarizationMiddleware(
        model=model,
        trigger=("tokens", 100),
        keep=("tokens", 10),
        system_prompt="S" * 400,
        max_context_tokens=200,
    )


def test_full_context_overhead_triggers_summary_and_reports_new_tokens(monkeypatch, caplog) -> None:
    caplog.set_level("INFO")
    events: list[dict] = []
    monkeypatch.setattr(middleware_module, "get_stream_writer", lambda: events.append)
    middleware = _notifying_middleware()
    messages = [HumanMessage(content="A" * 80), AIMessage(content="B" * 80)]

    update = middleware.before_model({"messages": messages}, None)

    assert update is not None
    assert [event["status"] for event in events] == ["started", "completed"]
    assert events[-1]["current_tokens"] > 0
    assert events[-1]["max_tokens"] == 200
    assert "开始自动压缩上下文" in caplog.text
    assert "上下文压缩完成" in caplog.text


def test_failed_summary_never_reports_completed(monkeypatch, caplog) -> None:
    events: list[dict] = []
    monkeypatch.setattr(middleware_module, "get_stream_writer", lambda: events.append)
    middleware = _notifying_middleware()

    def fail_summary(_messages):
        raise RuntimeError("summary provider failed")

    monkeypatch.setattr(middleware, "_create_summary", fail_summary)
    messages = [HumanMessage(content="A" * 80), AIMessage(content="B" * 80)]

    with pytest.raises(RuntimeError, match="summary provider failed"):
        middleware.before_model({"messages": messages}, None)

    assert [event["status"] for event in events] == ["started", "failed"]
    assert "上下文压缩失败" in caplog.text


def test_summary_resets_usage_calibration_but_preserves_last_checkpoint_count():
    messages = [
        AIMessage(content="旧回答", usage_metadata={"input_tokens": 5000, "output_tokens": 1, "total_tokens": 5001}),
        HumanMessage(content="摘要", additional_kwargs={"lc_source": "summarization"}),
        AIMessage(content="无用量信息"),
    ]
    assert latest_input_tokens(messages) == (0, 5000)
    assert latest_input_tokens(messages, since_summary=True) is None
    messages.append(
        AIMessage(content="新回答", usage_metadata={"input_tokens": 15, "output_tokens": 1, "total_tokens": 16})
    )
    assert latest_input_tokens(messages, since_summary=True) == (3, 15)


@pytest.mark.asyncio
async def test_async_summary_uses_same_progress_and_token_calculation(monkeypatch):
    events = []
    monkeypatch.setattr(middleware_module, "get_stream_writer", lambda: events.append)
    middleware = _notifying_middleware()
    messages = [HumanMessage(content="A" * 80), AIMessage(content="B" * 80)]
    state = {"messages": messages}
    sync_update = middleware.before_model(state, None)
    async_update = await middleware.abefore_model(state, None)
    assert [event["status"] for event in events] == ["started", "completed"] * 2
    assert events[:2] == events[2:]
    assert [m.content for m in async_update["messages"]] == [m.content for m in sync_update["messages"]]
