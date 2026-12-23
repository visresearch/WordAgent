"""单轮流式结果的去重、可见性与用量结算。"""

from langchain_core.messages import AIMessage, AIMessageChunk

from app.services.agent.streaming import AgentStream

MODEL = {"langgraph_node": "model"}


def test_model_update_and_message_share_text_reasoning_and_usage():
    stream = AgentStream(tool_log=[], show_thinking=True, mcp_tool_names=set())
    delta = AIMessageChunk(
        id="answer",
        content="不应重复显示",
        additional_kwargs={"reasoning_content": "推理"},
        response_metadata={
            "raw_token_usage": {"prompt_tokens": 41, "completion_tokens": 4, "prompt_cache_hit_tokens": 8}
        },
    )
    final = AIMessage(
        id="answer",
        content=[{"type": "thinking", "thinking": "推理"}, {"type": "text", "text": "回答"}],
        usage_metadata={"input_tokens": 42, "output_tokens": 5, "total_tokens": 47},
    )
    events = [
        *stream.feed("messages", (delta, MODEL)),
        *stream.feed("updates", {"model": {"messages": [final]}}),
        *stream.feed("messages", (final, MODEL)),
        *stream.finish(),
    ]
    assert [item["content"] for item in events if "content" in item] == ["推理", "回答"]
    assert stream.assistant_content == "回答"
    assert stream.tokens.totals([], stream.assistant_content) == {
        "input_tokens": 42,
        "output_tokens": 5,
        "cached_tokens": 8,
    }


def test_failed_attempt_keeps_billed_tokens_but_discards_text_and_hidden_reasoning():
    stream = AgentStream(tool_log=[], show_thinking=False, mcp_tool_names=set())
    first = AIMessageChunk(
        content="废弃回答",
        response_metadata={"usage": {"input_tokens": 7, "output_tokens": 1}},
    )
    retry = {"type": "status", "modelRetry": True}
    last = AIMessageChunk(
        content="<think>隐藏</think>正确回答",
        response_metadata={"token_usage": {"prompt_tokens": 9, "completion_tokens": 2}},
    )
    events = [
        *stream.feed("messages", (first, MODEL)),
        *stream.feed("custom", retry),
        *stream.feed("custom", {"type": "thinking", "content": "隐藏"}),
        *stream.feed("messages", (last, MODEL)),
        *stream.finish(),
    ]
    assert [item for item in events if item["type"] != "token_stats"] == [
        retry,
        {"type": "text", "content": "正确回答"},
    ]
    assert stream.assistant_content == "正确回答"
    assert stream.tokens.totals([], stream.assistant_content) == {
        "input_tokens": 16,
        "output_tokens": 3,
        "cached_tokens": 0,
    }
