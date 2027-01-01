import io
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import files as file_routes
from app.api.routes.templates import router
from app.services.documents import templates
from app.services.tools import callback, file_tools
from app.services.tools.document_tools import bridge, history

# The original is an opaque editor export. It must never be unpacked by the server.
WORD_EXPORT = b"PK\x03\x04opaque editor export"


@pytest.fixture
def sample_template(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    uid = uuid4()
    templates.save_template(uid, "报告", "old", "报告.docx", WORD_EXPORT, b'{"paragraphs":[]}')
    return uid


def test_archives_docx_full_json_and_instructions_then_makes_independent_copies(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    cache = tmp_path / "temp"
    cache.mkdir()
    diagram = cache / "diagram.png"
    diagram.write_bytes(b"preview bytes")

    source_bytes = WORD_EXPORT

    doc_json = {
        "paragraphs": [
            {"pStyle": "pS_1", "pageStart": 1, "runs": [{"text": "项目"}, {"text": "报告"}, {"url": str(diagram)}]},
            {"pageStart": 2, "runs": [{"text": "第二页正文"}]},
        ],
        "styles": {"pS_1": [1, 0, 0, 0, 0, 0, 0, "Title"]},
    }
    template_id = str(uuid4())
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/templates").json() == []
        fields = {"template_id": template_id, "name": "项目报告", "instructions": "# 使用说明\n编辑封面标题"}
        files = {
            "original": ("报告.docx", source_bytes),
            "document_json": ("document.json", json.dumps(doc_json)),
        }
        response = client.post("/templates", data=fields, files=files)
        assert response.status_code == 200, response.text
        entry = response.json()
        assert entry["coverLines"] == [{"text": "项目报告", "heading": True, "centered": True}]
        assert client.post("/templates", data=fields, files=files).json() == entry
        assert client.get("/templates").json() == [entry]
        assert client.get(f"/templates/{template_id}").json()["instructions"] == fields["instructions"] + "\n"
        assert client.get(f"/templates/{template_id}/file").content == source_bytes

        archived = tmp_path / "template" / template_id
        saved_json = json.loads((archived / "document.json").read_text(encoding="utf-8"))
        assert len(saved_json["paragraphs"]) == 2
        assert saved_json["styles"] == doc_json["styles"]
        diagram.unlink()
        assert (tmp_path / saved_json["paragraphs"][0]["runs"][-1]["url"]).read_bytes() == b"preview bytes"

        first = Path(client.post(f"/templates/{template_id}/copy").json()["path"])
        second = Path(client.post(f"/templates/{template_id}/copy").json()["path"])
        assert first != second
        assert first.read_bytes() == second.read_bytes() == source_bytes
        first.write_bytes(b"edited independently")
        assert (archived / "original.docx").read_bytes() == source_bytes

        response = client.post(
            "/templates",
            data={**fields, "template_id": str(uuid4())},
            files={
                **files,
                "original": ("invalid.docx", b"invalid document"),
            },
        )
        assert response.status_code == 400
        assert list((tmp_path / "template").iterdir()) == [archived]


def test_template_prompt_updates_are_persistent_and_conflicts_keep_newer_edit(sample_template):
    app = FastAPI()
    app.include_router(router)
    url = f"/templates/{sample_template}"
    new = "  # 新要求\n\n结论保留两行。  \n"
    with TestClient(app) as client:
        assert client.put(url + "/instructions", json={"previous": "old\n", "instructions": new}).status_code == 200
        assert client.put(url + "/instructions", json={"previous": "old\n", "instructions": "stale"}).status_code == 409
        assert client.put(url + "/instructions", json={"previous": new, "instructions": " \n "}).status_code == 400
        assert client.get(url).json()["instructions"] == new


def test_full_length_multiline_prompt_can_be_saved_again_after_multipart_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    uid = uuid4()
    prompt = "# 标题  \n\n".ljust(templates.MAX_INSTRUCTIONS_LENGTH, "文")
    multipart = prompt.replace("\n", "\r\n")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.post(
            "/templates",
            data={"template_id": str(uid), "name": "报告", "instructions": multipart},
            files={
                "original": ("报告.doc", bytes.fromhex("d0cf11e0a1b11ae1")),
                "document_json": ("document.json", b'{"paragraphs":[]}'),
            },
        )
        assert response.status_code == 200, response.text
        saved = client.get(f"/templates/{uid}").json()["instructions"]
        assert saved == prompt
        url = f"/templates/{uid}/instructions"
        assert client.put(url, json={"previous": saved, "instructions": saved}).status_code == 200
        assert client.put(url, json={"previous": saved, "instructions": saved + "文"}).status_code == 422


def test_bad_metadata_cannot_break_the_gallery_or_redirect_edits(sample_template):
    [entry] = templates.list_templates()
    uid = uuid4()
    folder = templates.get_template_root() / str(uid)
    folder.mkdir()
    (folder / "instructions.md").write_text("old")
    bad_date = {**entry, "id": str(uid), "createdAt": None}
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        for invalid in ("[", "[]", "null", json.dumps(entry), json.dumps(bad_date)):
            (folder / "metadata.json").write_text(invalid)
            assert client.get("/templates").json() == [entry]
            assert client.get(f"/templates/{uid}").status_code == 404
            result = client.put(f"/templates/{uid}/instructions", json={"previous": "old", "instructions": "new"})
            assert result.status_code == 404
            assert (folder / "instructions.md").read_text() == "old"
        retry = client.post(
            "/templates",
            data={"template_id": str(uid), "name": "报告", "instructions": "new"},
            files={
                "original": ("报告.docx", templates.get_template_original(sample_template).read_bytes()),
                "document_json": ("document.json", b'{"paragraphs":[]}'),
            },
        )
        assert retry.status_code == 409
        assert (folder / "instructions.md").read_text() == "old"
        assert client.get(f"/templates/{sample_template}").json()["instructions"] == "old\n"


def test_invalid_legacy_snapshot_does_not_trigger_parsing_of_original(sample_template):
    folder = templates.get_template_original(sample_template).parent
    (folder / "document.json").write_text("[]")
    assert not (folder / "assets/original").exists()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get(f"/templates/{sample_template}/snapshot").status_code == 422
        assert client.get(f"/templates/{sample_template}/file").status_code == 200


def test_archive_exposes_current_instructions_and_native_media_to_file_tools(tmp_path, monkeypatch):
    from PIL import Image

    from app.services.agent.tools import list_file, read_file

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_stream_writer", lambda: lambda event: None)
    uid = uuid4()
    (tmp_path / "temp").mkdir()
    picture = tmp_path / "temp/logo.png"
    Image.new("RGB", (20, 20), "blue").save(picture)
    snapshot = {
        "paragraphs": [{"runs": [{"text": "来自编辑器的正文"}]}],
        "sectionLayout": {"version": 1, "sections": [{"header": {"images": [{"url": "temp/logo.png"}]}}]},
    }
    templates.save_template(uid, "调研报告", "初稿", "报告.docx", WORD_EXPORT, json.dumps(snapshot).encode())
    templates.update_instructions(uid, "最新的写作说明", "初稿\n")

    folder = f"template/{uid}"
    assert folder in list_file.invoke({"path": "template"})
    assert "调研报告" in read_file.invoke({"path": f"{folder}/metadata.json"})
    assert "最新的写作说明" in read_file.invoke({"path": f"{folder}/instructions.md"})
    assert "assets/1.png" in list_file.invoke({"path": folder, "recursive": True})
    assert (tmp_path / folder / "assets/1.png").read_bytes() == picture.read_bytes()
    result = read_file.invoke({"path": f"{folder}/original.docx"})
    assert "来自编辑器的正文" in result and "document.json" in result
    assert "sectionLayout" in result and "opaque editor export" not in result
    (tmp_path / folder / "document.json").write_text("[]")
    assert "invalid" in read_file.invoke({"path": f"{folder}/original.docx"})


def test_word_can_fetch_both_kinds_of_template_images_after_cache_cleanup(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setenv("WENCE_DATA_DIR", str(tmp_path))
    project = templates.get_wence_project_dir()
    cache = project / "temp"
    cache.mkdir()
    picture = cache / "logo.png"
    Image.new("RGB", (12, 12), "blue").save(picture)
    logo = picture.read_bytes()
    uid = uuid4()
    body = {"paragraphs": [{"runs": [{"url": "temp/logo.png"}]}]}
    templates.save_template(uid, "报告", "保留图片", "报告.docx", WORD_EXPORT, json.dumps(body).encode())
    picture.unlink()
    exported = templates.read_snapshot(uid)["paragraphs"][0]["runs"][0]["url"]
    folder = f"template/{uid}"
    # Legacy gallery assets remain downloadable without reopening the original.
    legacy = project / folder / "assets/original"
    legacy.mkdir()
    (legacy / "image1.png").write_bytes(logo)
    app = FastAPI()
    app.include_router(file_routes.router, prefix="/api/chat")
    with TestClient(app) as client:
        for path in (exported, f"{folder}/assets/original/image1.png"):
            result = client.get("/api/chat/file", params={"path": path})
            assert result.status_code == 200
            assert result.headers["content-type"] == "image/png"
            assert result.content == logo
        for path in (
            f"{folder}/instructions.md",
            f"{folder}/original.docx",
            f"{folder}/assets/info.txt",
            f"{folder}/assets/../cover.png",
            f"temp/../{folder}/document.json",
            "template/invalid/assets/1.png",
        ):
            assert client.get("/api/chat/file", params={"path": path}).status_code == 403
        assert client.get("/api/chat/file", params={"path": f"{folder}/assets/missing.png"}).status_code == 404


def test_rejects_markup_exports_without_trying_to_package_them(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.post(
            "/templates",
            data={"template_id": str(uuid4()), "name": "报告", "instructions": "说明", "original_format": "flat-opc"},
            files={"original": ("云文档.docx", b"<xml/>"), "document_json": ("document.json", b'{"paragraphs":[]}')},
        )
        assert response.status_code == 422
        assert client.get("/templates").json() == []


def test_archive_renders_native_first_page(tmp_path, monkeypatch):
    from matplotlib.figure import Figure

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    pdf = io.BytesIO()
    Figure(figsize=(2, 3)).savefig(pdf, format="pdf")
    uid = uuid4()
    entry = templates.save_template(
        uid, "报告", "参考模板", "报告.docx", WORD_EXPORT, b'{"paragraphs":[]}', pdf.getvalue()
    )
    assert entry["previewPages"] == 1
    assert templates.get_preview_page(uid, 1).startswith(b"\x89PNG")


@pytest.mark.parametrize("preview", [b"broken PDF", b"x" * 65], ids=["invalid", "oversized"])
def test_unusable_pdf_does_not_discard_the_template_or_break_preview_requests(tmp_path, monkeypatch, preview):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(templates, "MAX_TEMPLATE_BYTES", 64)
    uid = uuid4()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.post(
            "/templates",
            data={"template_id": str(uid), "name": "报告", "instructions": "保留标题"},
            files={
                "original": ("报告.docx", WORD_EXPORT),
                "document_json": ("document.json", b'{"paragraphs":[]}'),
                "preview": ("preview.pdf", preview),
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["previewPages"] == 0
        pdf = templates.get_template_original(uid).with_name("preview.pdf")
        assert not pdf.exists()
        assert client.get(f"/templates/{uid}/file").content == WORD_EXPORT
        assert client.get(f"/templates/{uid}").json()["instructions"] == "保留标题\n"
        pdf.write_bytes(b"broken after capture")
        assert client.get(f"/templates/{uid}/pages/1").status_code == 404


@pytest.mark.parametrize("create_blank", [False, True], ids=["named-open-target", "new-blank-target"])
def test_main_agent_archives_the_read_document_and_writes_from_edited_guide(tmp_path, monkeypatch, create_blank):
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.utils.function_calling import convert_to_openai_tool

    from app.services.agent import skills
    from app.services.agent.tools import AGENT_BASE_TOOLS, summary_document

    schema = convert_to_openai_tool(summary_document)["function"]["parameters"]
    assert set(schema["properties"]) == set(schema["required"]) == {"name", "instructions"}
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(skills, "get_skills_dir", skills.get_builtin_skills_dir)
    monkeypatch.setattr(skills, "get_user_settings_file", lambda: tmp_path / "settings.json")
    source_id, target_id = 31, -57
    events = {}
    body = {"paragraphs": [{"runs": [{"text": "参考原稿"}]}]}

    def emit(event):
        if "requestId" in event and event["type"] != "generate_complete":
            events[event["requestId"]] = event

    def editor_reply(request_id, timeout=60):
        event = events[request_id]
        if event["type"] == "read_document":
            assert event["docId"] == source_id
            return {"documentId": source_id, "documentJson": body}
        if event["type"] == "summary_document":
            assert event["docId"] == source_id
            templates.save_template(
                UUID(request_id),
                event["name"],
                event["instructions"],
                "参考.docx",
                WORD_EXPORT,
                json.dumps(body).encode(),
            )
        elif event["type"] == "create_document":
            return {"success": True, "documentId": target_id}
        elif event["type"] == "json":
            assert event["docId"] == target_id
            assert event["content"]["paragraphs"][0]["runs"][0]["text"] == "新课题"
        else:
            pytest.fail(f"Unexpected editor event {event}")
        return {"success": True}

    monkeypatch.setattr(bridge, "get_stream_writer", lambda: emit)
    monkeypatch.setattr(bridge, "wait_for_frontend_response", editor_reply)

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    def turn(user, calls):
        responses = [
            AIMessage(content="", tool_calls=[{"id": str(uuid4()), "name": name, "args": args}]) for name, args in calls
        ]
        agent = create_agent(Model(responses=[*responses, AIMessage(content="完成")]), AGENT_BASE_TOOLS)
        state = agent.invoke({"messages": [HumanMessage(content=user)]})
        results = [message for message in state["messages"] if isinstance(message, ToolMessage)]
        assert not [(m.name, m.content) for m in results if m.status != "success"]
        return [message.content for message in results]

    token = callback._current_chat_id.set("template-roundtrip")
    try:
        guide, _, receipt = turn(
            "总结参考.docx为模板",
            [
                ("load_skill_context", {"skill_name": "word-template-summary"}),
                ("read_document", {"docId": source_id}),
                ("summary_document", {"name": "调研模板", "instructions": "初稿"}),
            ],
        )
        assert "summary_document" in guide
        entry = json.loads(receipt)
        assert entry["success"]
        folder = f"template/{entry['id']}"
        templates.update_instructions(UUID(entry["id"]), "采用新的课题标题", "初稿\n")
        request = "用调研模板另起空白文档" if create_blank else "按调研模板写进已打开的终稿.docx"
        guide, folders, metadata, prompt, *writes = turn(
            request,
            [
                ("load_skill_context", {"skill_name": "word-template-writing"}),
                ("list_file", {"path": "template"}),
                ("read_file", {"path": f"{folder}/metadata.json"}),
                ("read_file", {"path": entry["instructionsPath"]}),
                *([("create_document", {})] if create_blank else []),
                (
                    "generate_document",
                    {
                        "docId": target_id,
                        "insertParaID": 0,
                        "document": {
                            "paragraphs": [{"pStyle": "pS_1", "runs": [{"text": "新课题", "rStyle": "rS_1"}]}],
                            "styles": {
                                "pS_1": ["left", 0, 0, 0, 0, 0, 0, "", 0],
                                "rS_1": ["宋体", 12, 0, 0, 0, "", "", 0, 0, 0, 0],
                            },
                        },
                    },
                ),
            ],
        )
        assert "list_file" in guide and "read_file" in guide
        assert folder in folders and "调研模板" in metadata
        assert "采用新的课题标题" in prompt
        assert [event["type"] for event in events.values()].count("create_document") == int(create_blank)
        if create_blank:
            assert f"documentId={target_id}" in writes[0]
        assert json.loads(writes[-1])["success"]
        assert (tmp_path / folder / "original.docx").read_bytes() == WORD_EXPORT
    finally:
        callback._current_chat_id.reset(token)


def test_summary_requires_one_confirmed_source_in_the_current_turn():
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    requests = AIMessage(
        content="", tool_calls=[{"id": str(i), "name": "read_document", "args": {"docId": i}} for i in (1, 2)]
    )
    reads = [
        ToolMessage(name="read_document", tool_call_id=str(i), content=json.dumps({"meta": {"documentId": i}}))
        for i in (1, 2)
    ]
    assert history.summary_source([requests, *reads]) is None
    assert history.summary_source([requests, reads[0]]) is None
    assert history.summary_source([requests, *reads, HumanMessage(content="总结这份")]) is None


def test_existing_chat_download_link_still_serves_its_archived_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    uid = uuid4()
    folder = tmp_path / "documents" / uid.hex
    folder.mkdir(parents=True)
    path = folder / "旧稿.docx"
    path.write_bytes(WORD_EXPORT)
    (folder / "~$旧稿.docx").touch()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get(f"/templates/output/{uid}/file").content == path.read_bytes()
        assert client.get(f"/templates/output/{uuid4()}/file").status_code == 404


def test_read_file_always_delegates_uploaded_docx_to_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(file_tools, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_stream_writer", lambda: None)
    monkeypatch.setattr(callback, "has_active_chat", lambda: True)
    upload = tmp_path / "uploads" / f"{uuid4().hex}_附件.docx"
    upload.parent.mkdir()
    upload.write_bytes(WORD_EXPORT)
    events = []
    monkeypatch.setattr(bridge, "get_stream_writer", lambda: events.append)
    reply = {"success": True, "attachmentText": "第一段\n第二段\n第三段"}
    monkeypatch.setattr(bridge, "wait_for_frontend_response", lambda request_id, timeout: reply)
    read = file_tools.build_read_file("read").invoke
    path = upload.relative_to(tmp_path).as_posix()
    result = read({"path": f"{path}:2"})
    assert "第二段" in result and "第一段" not in result
    assert events[0]["type"] == "read_word_attachment" and events[0]["path"] == path
    assert "opaque" not in str(events)
    reply.clear()
    reply.update(success=False, error="host rejected file")
    assert "host rejected file" in read({"path": path})
    monkeypatch.setattr(callback, "has_active_chat", lambda: False)
    assert "read_document" in read({"path": path})
    assert len(events) == 2


def test_read_file_can_use_snapshot_after_original_is_removed(sample_template, monkeypatch):
    path = templates.get_template_original(sample_template)
    monkeypatch.setattr(file_tools, "get_wence_project_dir", lambda: path.parents[2])
    monkeypatch.setattr(file_tools, "get_stream_writer", lambda: None)
    path.unlink()
    read = file_tools.build_read_file("read").invoke
    folder = f"template/{sample_template}"
    result = read({"path": f"{folder}/original.docx"})
    assert "paragraphs" in result and result == read({"path": f"{folder}/document.json"})
