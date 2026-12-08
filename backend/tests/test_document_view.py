import asyncio
import base64
import io
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest
from langchain_core.language_models.fake_chat_models import FakeListChatModel, FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.memory import InMemorySaver
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from PIL import Image

from app.api.routes import files
from app.services import document_view
from app.services.middleware import document_view as view_middleware
from app.services.middleware.document_view import DocumentViewMiddleware
from app.services.middleware.image_paths import ImagePathMiddleware
from app.services.tools import document_tools


@pytest.fixture
def pdf_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(document_view, "get_temp_dir", lambda: tmp_path)
    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        for size, color in [((8, 5), "blue"), ((6, 8), "red"), ((8, 5), "green")]:
            pdf.savefig(Figure(figsize=size, facecolor=color))
    return buffer.getvalue()


def test_document_view_endpoint_renders_inclusive_range_at_fixed_dpi(pdf_bytes, tmp_path):
    app = FastAPI()
    app.include_router(files.router, prefix="/api/chat")

    def render(client, request_id, start, end, mode):
        return client.post(
            f"/api/chat/document-view/{request_id}",
            params={"page_start": start, "page_end": end, "mode": mode},
            files={"file": ("editor.pdf", pdf_bytes, "application/pdf")},
        )

    with TestClient(app) as client:
        single_id = uuid4()
        response = render(client, single_id, 2, 3, "single")
        assert response.is_success, response.text
        _, page_2 = document_view.view_images(single_id, 2, 2, "single")[0]
        _, page_3 = document_view.view_images(single_id, 3, 3, "single")[0]
        with Image.open(page_2) as portrait, Image.open(page_3) as landscape:
            assert portrait.size == (720, 960)
            assert landscape.size == (960, 600)
            assert portrait.info["dpi"][0] == pytest.approx(120, abs=0.02)

        combined_id = uuid4()
        assert render(client, combined_id, 2, 3, "combine").is_success
        _, combined = document_view.view_images(combined_id, 2, 3, "combine")[0]
        with Image.open(combined) as image:
            assert image.size == (960, 1560)
            assert image.getpixel((0, 0)) == (255, 255, 255)
            assert image.getpixel((480, 0)) == (255, 0, 0)
            assert image.getpixel((480, 960)) == (0, 128, 0)
        assert len(list(combined.parent.iterdir())) == 1

        invalid_id = uuid4()
        assert render(client, invalid_id, 3, 2, "combine").status_code == 400
        missing = render(client, invalid_id, 2, 4, "single")
        assert missing.status_code == 400
        assert "3 pages" in missing.json()["detail"]
        assert not list(tmp_path.rglob("*.pdf"))
        assert not (tmp_path / "view_document" / str(invalid_id)).exists()


@pytest.mark.parametrize(("async_model", "doc_id"), [(False, None), (True, 83)])
def test_view_document_sends_image_and_saved_path_only_to_next_model_request(
    pdf_bytes, monkeypatch, async_model, doc_id
):
    events = []
    received = []
    monkeypatch.setattr(document_tools, "get_stream_writer", lambda: events.append)

    def finish_render(request_id, timeout):
        pending = events[-1]
        assert pending["type"] == "view_document"
        assert pending["requestId"] == request_id
        assert pending["docId"] == (doc_id or 0)
        document_view.render_document_view(
            pdf_bytes,
            UUID(request_id),
            pending["page_start"],
            pending["page_end"],
            pending["mode"],
        )
        return {"success": True, "documentId": 83, "documentName": "Copy.docx"}

    monkeypatch.setattr(document_tools, "_wait_for_frontend_response", finish_render)

    class VisionRecorder(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            received.append(messages)
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    args = {"page_start": 2, "page_end": 3, "mode": "combine"}
    if doc_id is not None:
        args["docId"] = doc_id
    graph = create_agent(
        VisionRecorder(
            responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "view_document",
                            "id": "view-call",
                            "args": args,
                        }
                    ],
                ),
                AIMessage(content="Viewed the page images."),
            ]
        ),
        tools=[document_tools.view_document],
        middleware=[ImagePathMiddleware(), DocumentViewMiddleware()],
        checkpointer=InMemorySaver(),
    )
    config = {"configurable": {"thread_id": "document-view"}}
    conversation = {"messages": [HumanMessage(content="Show pages 2 and 3.")]}
    chat_token = document_tools._current_chat_id.set("document-view-chat")
    try:
        if async_model:
            asyncio.run(graph.ainvoke(conversation, config))
        else:
            graph.invoke(conversation, config)
    finally:
        document_tools._current_chat_id.reset(chat_token)

    visible_message = received[1][-1]
    assert isinstance(visible_message, HumanMessage)
    png = document_view.view_images(UUID(events[-1]["requestId"]), 2, 3, "combine")[0][1]
    assert png.as_posix() in visible_message.content[1]["text"]
    assert visible_message.content[2]["type"] == "image"
    assert visible_message.content[2]["mime_type"] == "image/jpeg"
    assert visible_message.content[2]["base64"]
    history = graph.get_state(config).values["messages"]
    tool_result = next(message for message in history if isinstance(message, ToolMessage))
    assert png.as_posix() in tool_result.content
    assert "Copy.docx (documentId=83)" in tool_result.content
    assert visible_message not in history
    assert all("base64" not in str(message.content) for message in history)


def test_view_document_rejects_render_from_a_different_document(monkeypatch):
    monkeypatch.setattr(document_tools, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(
        document_tools, "_wait_for_frontend_response", lambda *args, **kwargs: {"success": True, "documentId": 14}
    )
    token = document_tools._current_chat_id.set("verify-render-target")
    try:
        result = document_tools.view_document.invoke(
            {
                "name": "view_document",
                "id": "render-call",
                "type": "tool_call",
                "args": {"page_start": 1, "page_end": 1, "mode": "single", "docId": -10},
            }
        )
    finally:
        document_tools._current_chat_id.reset(token)
    assert "did not confirm the requested document" in result.content
    assert result.artifact is None


def test_agent_rejects_more_than_two_pages_before_asking_editor(monkeypatch):
    def unexpected_writer():
        pytest.fail("An oversized vision range must not reach the editor")

    monkeypatch.setattr(document_tools, "get_stream_writer", unexpected_writer)
    for mode in ("single", "combine"):
        result = document_tools.view_document.invoke(
            {
                "name": "view_document",
                "id": mode,
                "type": "tool_call",
                "args": {"page_start": 1, "page_end": 5, "mode": mode},
            }
        )
        assert "View at most 2 pages" in result.content
        assert result.artifact is None


def test_vision_image_payload_is_bounded_jpeg_and_original_png_remains(tmp_path, monkeypatch):
    monkeypatch.setattr(document_view, "get_temp_dir", lambda: tmp_path)
    path = document_view.view_images(uuid4(), 1, 1, "single")[0][1]
    path.parent.mkdir(parents=True)
    Image.effect_noise((2200, 2400), 100).convert("RGB").save(path)
    original = path.read_bytes()
    assert len(original) > document_view._VISION_MAX_BYTES
    block = document_view.document_view_image_block(path)
    encoded = base64.b64decode(block["base64"])
    assert block["mime_type"] == "image/jpeg"
    assert len(encoded) <= document_view._VISION_MAX_BYTES
    with Image.open(io.BytesIO(encoded)) as preview:
        assert preview.format == "JPEG"
        assert max(preview.size) <= document_view._VISION_MAX_EDGE
    assert path.read_bytes() == original


def _vision_request(monkeypatch, count=2, model=None):
    monkeypatch.setattr(
        view_middleware,
        "document_view_image_block",
        lambda _: {"type": "image", "mime_type": "image/jpeg", "base64": "AAAA"},
    )
    model = model or FakeMessagesListChatModel(responses=[AIMessage(content="done")])
    message = ToolMessage(
        name="view_document",
        tool_call_id="view",
        content="Saved original PNG paths",
        artifact={"images": [(f"Page {i}", f"/page-{i}.png") for i in range(1, count + 1)]},
    )
    return ModelRequest(
        model=model,
        messages=[HumanMessage(content="Inspect the document"), message],
        tools=[document_tools.view_document, document_tools.read_section_layout],
    )


def test_vision_request_caps_total_images_across_tool_results(monkeypatch):
    request = _vision_request(monkeypatch, count=4)
    request = request.override(
        messages=[
            *request.messages,
            ToolMessage(
                name="view_document",
                tool_call_id="second",
                content="Saved PNG",
                artifact={"images": [("Page 5", "/page-5.png")]},
            ),
        ]
    )
    updated = view_middleware._with_document_views(request)
    assert len(view_middleware._attached_images(request, updated)) == 2
    assert "3 more were rendered" in updated.messages[-1].content[-1]["text"]
    assert len(request.messages) == 3


def test_stalled_vision_cancels_two_then_one_image_and_continues_text_only(monkeypatch):
    request = _vision_request(monkeypatch)
    events = []
    monkeypatch.setattr(view_middleware, "get_stream_writer", lambda: events.append)
    middleware = DocumentViewMiddleware(first_token_timeout=0.03)
    attempts = []
    cancelled = []

    async def model_handler(candidate):
        count = len(view_middleware._attached_images(request, candidate))
        attempts.append(count)
        if count:
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.append(count)
                raise
        assert "vision model request failed" in candidate.messages[-1].content
        assert "view_document" not in [tool.name for tool in candidate.tools]
        return "completed from text"

    async def run():
        assert await middleware.awrap_model_call(request, model_handler) == "completed from text"
        assert await middleware.awrap_model_call(request, model_handler) == "completed from text"

    asyncio.run(run())
    assert attempts == [2, 1, 0, 0]
    assert cancelled == [2, 1]
    assert len(events) == 2
    assert "单张图片" in events[0]["content"]
    assert "本轮停止图片查看" in events[1]["content"]
    assert len(request.messages) == 2
    assert request.model.callbacks is None


def test_first_streaming_token_removes_first_response_deadline(monkeypatch):
    model = FakeListChatModel(responses=["1234567"], sleep=0.03)
    request = _vision_request(monkeypatch, count=1, model=model)
    middleware = DocumentViewMiddleware(first_token_timeout=0.15)
    attempts = []

    async def model_handler(candidate):
        attempts.append(len(view_middleware._attached_images(request, candidate)))
        return await candidate.model.ainvoke(candidate.messages, stream=True)

    result = asyncio.run(middleware.awrap_model_call(request, model_handler))
    # Full streaming takes >0.15s, but the first token arrives in time.
    assert result.content == "1234567"
    assert attempts == [1]
    assert not middleware._vision_unavailable


def test_empty_responses_stream_events_do_not_prevent_vision_fallback(monkeypatch):
    request = _vision_request(monkeypatch)
    middleware = DocumentViewMiddleware(first_token_timeout=0.03)
    attempts = []

    async def model_handler(candidate):
        count = len(view_middleware._attached_images(request, candidate))
        attempts.append(count)
        if count:
            observer = candidate.model.callbacks[-1]
            observer.on_llm_new_token("", chunk=ChatGenerationChunk(message=AIMessageChunk(content="")))
            observer.on_llm_new_token(
                "",
                chunk=ChatGenerationChunk(
                    message=AIMessageChunk(content=[{"type": "reasoning", "id": "rs-started", "summary": []}])
                ),
            )
            await asyncio.sleep(10)
        return "continued using text"

    assert asyncio.run(middleware.awrap_model_call(request, model_handler)) == "continued using text"
    assert attempts == [2, 1, 0]


def test_real_reasoning_delta_starts_idle_watchdog_and_does_not_replay_partial_response(monkeypatch):
    request = _vision_request(monkeypatch)
    middleware = DocumentViewMiddleware(first_token_timeout=0.2, idle_timeout=0.03)
    attempts = []

    async def model_handler(candidate):
        attempts.append(candidate)
        observer = candidate.model.callbacks[-1]
        observer.on_llm_new_token(
            "",
            chunk=ChatGenerationChunk(
                message=AIMessageChunk(
                    content=[{"type": "reasoning", "summary": [{"type": "summary_text", "text": "Inspecting"}]}]
                )
            ),
        )
        await asyncio.sleep(10)

    with pytest.raises(view_middleware._VisionInterruptedError):
        asyncio.run(middleware.awrap_model_call(request, model_handler))
    assert len(attempts) == 1


def test_single_image_retry_can_succeed_without_disabling_vision(monkeypatch):
    request = _vision_request(monkeypatch)
    middleware = DocumentViewMiddleware(first_token_timeout=0.03)
    attempts = []

    async def model_handler(candidate):
        count = len(view_middleware._attached_images(request, candidate))
        attempts.append(count)
        if count == 2:
            raise ConnectionError("stream disconnected before completion")
        return "single image inspected"

    async def run():
        assert await middleware.awrap_model_call(request, model_handler) == "single image inspected"
        assert await middleware.awrap_model_call(request, model_handler) == "single image inspected"

    asyncio.run(run())
    assert attempts == [2, 1, 1]
    assert not middleware._vision_unavailable


def test_vision_stream_error_after_first_token_is_not_replayed(monkeypatch):
    request = _vision_request(monkeypatch)
    middleware = DocumentViewMiddleware(first_token_timeout=0.1)
    attempts = []

    async def model_handler(candidate):
        attempts.append(candidate)
        candidate.model.callbacks[-1].on_llm_new_token("partial")
        raise ConnectionError("stream disconnected before completion")

    with pytest.raises(ConnectionError):
        asyncio.run(middleware.awrap_model_call(request, model_handler))
    assert len(attempts) == 1


def test_stopping_vision_call_cancels_it_without_fallback(monkeypatch):
    request = _vision_request(monkeypatch)
    middleware = DocumentViewMiddleware(first_token_timeout=1.0)
    attempts = []
    cancelled = []

    async def run():
        entered = asyncio.Event()

        async def model_handler(candidate):
            attempts.append(candidate)
            entered.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

        task = asyncio.create_task(middleware.awrap_model_call(request, model_handler))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert len(attempts) == 1
    assert cancelled == [True]
