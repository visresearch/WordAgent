import io
import json
from pathlib import Path
from uuid import UUID, uuid4

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.templates import router
from app.services import templates
from app.services.tools import template_tools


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

        response = client.post("/templates", data={**fields, "template_id": str(uuid4())}, files={
            **files, "original": ("invalid.docx", b"invalid document"),
        })
        assert response.status_code == 400
        assert list((tmp_path / "template").iterdir()) == [archived]


def test_archive_tool_requests_original_and_waits_for_matching_confirmation(monkeypatch):
    events = []
    monkeypatch.setattr(template_tools, "get_stream_writer", lambda: events.append)
    monkeypatch.setattr(template_tools, "is_stop_requested", lambda chat_id: False)

    def confirm(request_id, timeout):
        assert request_id == events[0]["requestId"]
        assert events[0]["docId"] == 31
        return {"success": True}

    monkeypatch.setattr(template_tools, "_wait_for_frontend_mutation", confirm)
    turn = template_tools._current_chat_id.set("test-chat")
    try:
        result = template_tools.save_document_template.invoke({
            "docId": "31", "name": "年度报告", "instructions": "# 格式要求",
        })
    finally:
        template_tools._current_chat_id.reset(turn)
    assert result["instructionsPath"] == f"template/{events[0]['requestId']}/instructions.md"
    assert result["success"]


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


def test_composition_uses_native_blocks_and_original_media_with_an_old_capture(tmp_path, monkeypatch):
    from app.services import template_writer as writer
    from PIL import Image

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    template_id = uuid4()
    folder = templates.get_template_root() / str(template_id)
    folder.mkdir()
    source = Document()
    source.add_heading("旧课题", level=1)
    table = source.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "作者"
    table.cell(0, 1).text = "旧姓名"
    source.add_paragraph("有缩进的正文").paragraph_format.keep_together = True
    picture = tmp_path / "header.png"
    Image.new("RGB", (20, 20), "blue").save(picture)
    source.sections[0].header.paragraphs[0].add_run().add_picture(str(picture))
    source.save(folder / "original.docx")
    original = (folder / "original.docx").read_bytes()
    assert templates.template_images(template_id) == ["original/image1.png"]
    assert templates.get_template_image(template_id, "original/image1.png").read_bytes() == picture.read_bytes()
    assert writer.native_layout(template_id)[1].endswith("作者 | 旧姓名")
    block = writer.TemplateBlock
    output = writer.compose_document(template_id, "调研成稿", [
        block(source=0, texts=["新课题"]), block(source=1, texts=[None, "新作者"]),
        block(source=2, texts=["独立正文一"]), block(source=2, texts=["独立正文二"]),
    ])
    result = Document(tmp_path / output["path"])
    assert [p.text for p in result.paragraphs] == ["新课题", "独立正文一", "独立正文二"]
    assert result.paragraphs[0].style.name == "Heading 1"
    assert result.paragraphs[-1].paragraph_format.keep_together
    assert result.tables[0].cell(0, 1).text == "新作者"
    assert result.sections[0].header._element.xpath(".//a:blip")
    assert (folder / "original.docx").read_bytes() == original


def test_writer_reads_latest_saved_prompt_and_can_inspect_original_image(tmp_path, monkeypatch):
    import asyncio
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage, HumanMessage
    from PIL import Image
    from app.services import template_agent, template_writer

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    template_id = uuid4()
    source = Document()
    source.add_paragraph("正文样例")
    image_path = tmp_path / "logo.png"
    Image.new("RGB", (20, 20), "red").save(image_path)
    source.add_picture(str(image_path))
    file = io.BytesIO()
    source.save(file)
    snapshot = {"paragraphs": [{"pStyle": "pS", "runs": [{"text": "正文样例"}]}], "styles": {"pS": []}}
    templates.save_template(template_id, "样例", "初稿", "样例.docx", file.getvalue(), json.dumps(snapshot).encode())
    templates.update_instructions(template_id, "采用新提示词", "初稿\n")
    seen = []

    class FakeModel(FakeMessagesListChatModel):
        def bind_tools(self, *args, **kwargs):
            return self

        def _generate(self, messages, *args, **kwargs):
            seen.extend(messages)
            return super()._generate(messages, *args, **kwargs)

    def call(name, args):
        return AIMessage(content="", tool_calls=[{"id": str(uuid4()), "name": name, "args": args}])
    model = FakeModel(responses=[
        call("read_template_blocks", {"start": 0, "count": 1}),
        call("view_template_image", {"name": "original/image1.png"}),
        call("draft_template_section", {"name": "正文", "blocks": [{"source": 0, "texts": ["生成的新正文"]}]}),
        call("compose_template_document", {"title": "测试", "section_names": ["正文"], "blocks": []}),
    ])
    monkeypatch.setattr(template_agent, "init_chat_model_with_reasoning", lambda *a, **kw: model)
    monkeypatch.setattr(template_agent, "resolve_model", lambda *a: "test")
    monkeypatch.setattr(template_agent, "load_skill_context", lambda name: "Skill: " + name)
    output = asyncio.run(template_agent.write_article(template_id, "测试写作"))
    assert "采用新提示词" in next(m.content for m in seen if isinstance(m, HumanMessage))
    assert any(isinstance(m.content, list) and any(p.get("type") == "image" for p in m.content) for m in seen)
    generated = template_writer.generated_file(UUID(output["id"]))
    assert Document(generated).paragraphs[0].text == "生成的新正文"
    for prefix in (".~", "~$"):
        (generated.parent / (prefix + generated.name)).write_bytes(b"editor lock")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        url = f"/templates/output/{output['id']}"
        assert client.get(url + "/file").content == generated.read_bytes()
        assert Path(client.post(url + "/open").json()["path"]) == generated


def test_archive_includes_native_pages_and_refreshes_inherited_header_fields(tmp_path, monkeypatch):
    from app.services import template_writer as writer
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from matplotlib.figure import Figure

    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    source = Document()
    source.add_paragraph("旧报告")
    section = source.sections[0]
    header = section.header.paragraphs[0]
    def field(paragraph, instruction, old):
        for stage in ("begin", "separate", "end"):
            run = paragraph.add_run()
            marker = OxmlElement("w:fldChar")
            marker.set(qn("w:fldCharType"), stage)
            run._r.append(marker)
            if stage == "begin":
                code = OxmlElement("w:instrText")
                code.text = instruction
                paragraph.add_run()._r.append(code)
            elif stage == "separate":
                paragraph.add_run(old)
    field(header, " REF title ", "旧报告")
    footer = section.footer.paragraphs[0]
    field(footer, " PAGE ", "5")
    for text in (" 页 共 ", "19", " 页"):
        footer.add_run(text)
    original, pdf = io.BytesIO(), io.BytesIO()
    source.save(original)
    Figure(figsize=(2, 3)).savefig(pdf, format="pdf")
    uid = uuid4()
    entry = templates.save_template(uid, "报告", "参考模板", "报告.docx", original.getvalue(),
                                    b'{"paragraphs":[]}', pdf.getvalue())
    assert entry["previewPages"] == 1
    assert templates.get_preview_page(uid, 1).startswith(b"\x89PNG")
    output = writer.compose_document(uid, "新题名", [writer.TemplateBlock(source=0, texts=["新正文"])])
    new = Document(tmp_path / output["path"])
    assert new.sections[0].header.paragraphs[0].text == "新题名"
    assert new.sections[0].header._element.xpath(".//w:instrText")[0].text.strip() == "TITLE"
    assert new.sections[0].footer._element.xpath(".//w:fldSimple")[0].get(qn("w:instr")).strip() == "NUMPAGES"
