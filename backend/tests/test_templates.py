import base64
import io
import json
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.templates import router
from app.services.documents import templates
from app.services.tools import callback, file_tools
from app.services.tools.document_tools import bridge, history


def test_archives_docx_full_json_and_instructions_then_makes_independent_copies(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    cache = tmp_path / "temp"
    cache.mkdir()
    diagram = cache / "diagram.png"
    diagram.write_bytes(b"preview bytes")

    document = Document()
    document.add_heading("项目报告", 0)
    document.sections[0].header.paragraphs[0].text = "固定页眉"
    source = io.BytesIO()
    document.save(source)
    source_bytes = source.getvalue()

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
        assert Document(first).sections[0].header.paragraphs[0].text == "固定页眉"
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


def test_template_prompt_updates_are_persistent_and_conflicts_keep_newer_edit(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    template_id = uuid4()
    folder = templates.get_template_root() / str(template_id)
    folder.mkdir()
    (folder / "metadata.json").write_text("{}")
    (folder / "instructions.md").write_text("old\n")
    app = FastAPI()
    app.include_router(router)
    url = f"/templates/{template_id}"
    new = "  # 新要求\n\n结论保留两行。  \n"
    with TestClient(app) as client:
        assert client.put(url + "/instructions", json={"previous": "old\n", "instructions": new}).status_code == 200
        assert client.put(url + "/instructions", json={"previous": "old\n", "instructions": "stale"}).status_code == 409
        assert client.put(url + "/instructions", json={"previous": new, "instructions": " \n "}).status_code == 400
        assert client.get(url).json()["instructions"] == new


def test_archive_exposes_current_instructions_and_native_media_to_file_tools(tmp_path, monkeypatch):
    from PIL import Image

    from app.services.agent.tools import list_file, read_file

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_wence_project_dir", lambda: tmp_path)
    monkeypatch.setattr(file_tools, "get_stream_writer", lambda: lambda event: None)
    uid = uuid4()
    doc = Document()
    picture = tmp_path / "logo.png"
    Image.new("RGB", (20, 20), "blue").save(picture)
    doc.sections[0].header.paragraphs[0].add_run().add_picture(str(picture))
    original = io.BytesIO()
    doc.save(original)
    templates.save_template(uid, "调研报告", "初稿", "报告.docx", original.getvalue(), b'{"paragraphs":[]}')
    templates.update_instructions(uid, "最新的写作说明", "初稿\n")

    folder = f"template/{uid}"
    assert folder in list_file.invoke({"path": "template"})
    assert "调研报告" in read_file.invoke({"path": f"{folder}/metadata.json"})
    assert "最新的写作说明" in read_file.invoke({"path": f"{folder}/instructions.md"})
    assert "assets/original/image1.png" in list_file.invoke({"path": folder, "recursive": True})
    originals = tmp_path / folder / "assets/original"
    assert (originals / "image1.png").read_bytes() == picture.read_bytes()
    (originals / "image1.png").unlink()
    originals.rmdir()
    templates.prepare_template_archives()
    assert (originals / "image1.png").read_bytes() == picture.read_bytes()
    assert "最新的写作说明" in read_file.invoke({"path": f"{folder}/instructions.md"})


def test_flat_opc_cloud_export_archives_complete_document_sections_and_media(tmp_path, monkeypatch):
    from lxml import etree
    from PIL import Image

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    logo = io.BytesIO()
    Image.new("RGB", (20, 20), "blue").save(logo, format="PNG")
    document = Document()
    document.add_paragraph("云文档的当前内容")
    header = document.sections[0].header.paragraphs[0]
    header.text = "固定页眉"
    header.add_run().add_picture(logo)
    original = io.BytesIO()
    document.save(original)
    ns = templates._FLAT_OPC
    flat = etree.Element(f"{{{ns}}}package", nsmap={"pkg": ns})
    with ZipFile(original) as package:
        types = etree.fromstring(package.read("[Content_Types].xml"))
        overrides = {node.get("PartName"): node.get("ContentType") for node in types if node.get("PartName")}
        defaults = {node.get("Extension"): node.get("ContentType") for node in types if node.get("Extension")}
        for name in package.namelist():
            if name == "[Content_Types].xml":
                continue
            content_type = overrides.get("/" + name) or defaults[name.rsplit(".", 1)[1]]
            part = etree.SubElement(
                flat,
                f"{{{ns}}}part",
                {
                    f"{{{ns}}}name": "/" + name,
                    f"{{{ns}}}contentType": content_type,
                },
            )
            content = package.read(name)
            if name.endswith((".xml", ".rels")):
                etree.SubElement(part, f"{{{ns}}}xmlData").append(etree.fromstring(content))
            else:
                etree.SubElement(part, f"{{{ns}}}binaryData").text = base64.b64encode(content).decode()
    app = FastAPI()
    app.include_router(router)
    uid = uuid4()
    with TestClient(app) as client:
        response = client.post(
            "/templates",
            data={
                "template_id": str(uid),
                "name": "云文档",
                "instructions": "使用页眉",
                "original_format": "flat-opc",
            },
            files={
                "original": ("云文档.docx", etree.tostring(flat, encoding="UTF-8")),
                "document_json": ("document.json", b'{"paragraphs":[]}'),
            },
        )
    assert response.is_success, response.text
    source = templates.get_template_original(uid)
    archived = Document(source)
    assert archived.paragraphs[0].text == "云文档的当前内容"
    assert archived.sections[0].header.paragraphs[0].text == "固定页眉"
    assert (source.parent / "assets/original/image1.png").read_bytes() == logo.getvalue()


def test_flat_opc_rejects_unsafe_part_names_and_missing_document():
    ns = templates._FLAT_OPC
    for name in ("/../outside", "/word/../outside", "/word/document.xml"):
        invalid = (
            f'<pkg:package xmlns:pkg="{ns}"><pkg:part pkg:name="{name}" pkg:contentType="text/xml">'
            "<pkg:xmlData><test/></pkg:xmlData></pkg:part></pkg:package>"
        )
        with pytest.raises(ValueError):
            templates.package_flat_opc(invalid.encode())


def test_archive_renders_native_first_page(tmp_path, monkeypatch):
    from matplotlib.figure import Figure

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    original, pdf = io.BytesIO(), io.BytesIO()
    Document().save(original)
    Figure(figsize=(2, 3)).savefig(pdf, format="pdf")
    uid = uuid4()
    entry = templates.save_template(
        uid, "报告", "参考模板", "报告.docx", original.getvalue(), b'{"paragraphs":[]}', pdf.getvalue()
    )
    assert entry["previewPages"] == 1
    assert templates.get_preview_page(uid, 1).startswith(b"\x89PNG")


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
    source = Document()
    source.add_paragraph("参考原稿")
    original = io.BytesIO()
    source.save(original)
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
                original.getvalue(),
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
        assert (tmp_path / folder / "original.docx").read_bytes() == original.getvalue()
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
    Document().save(path)
    (folder / "~$旧稿.docx").touch()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get(f"/templates/output/{uid}/file").content == path.read_bytes()
        assert client.get(f"/templates/output/{uuid4()}/file").status_code == 404
