import io
import json
from uuid import uuid4

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.templates import router
from app.services.documents import templates
from app.services.documents.sections import SectionEdit, apply_section_edits, describe_sections


def archive(tmp_path, monkeypatch, doc):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    source = io.BytesIO()
    doc.save(source)
    uid = uuid4()
    templates.save_template(uid, "模板", "示例", "模板.docx", source.getvalue(), b'{"paragraphs":[]}')
    return uid


def complex_field(p, codes, value):
    for stage in ("begin", "separate", "end"):
        marker = OxmlElement("w:fldChar")
        marker.set(qn("w:fldCharType"), stage)
        p.add_run()._r.append(marker)
        if stage == "begin":
            for chunk in codes:
                node = OxmlElement("w:instrText")
                node.text = chunk
                p.add_run()._r.append(node)
        if stage == "separate":
            p.add_run(value)


def test_layout_distinguishes_complex_and_simple_fields_from_literal_page_totals():
    doc = Document()
    doc.add_paragraph("封面")
    footer = doc.sections[0].footer
    for simple in (False, True):
        p = footer.add_paragraph()
        complex_field(p, [" PA", "GE "], "1")
        p.add_run(" 页 共 ")
        if simple:
            field = OxmlElement("w:fldSimple")
            field.set(qn("w:instr"), " NUMPAGES ")
            field.append(p.add_run("22")._r)
            p._p.append(field)
        else:
            complex_field(p, [" NUM", "PAGES "], "22")
        p.add_run(" 页")
    p = footer.add_paragraph()
    complex_field(p, [" PAGE "], "1")
    p.add_run(" of 2")
    p.add_run("2 pages")
    doc.add_section()
    doc.add_paragraph("正文")
    apply_section_edits(doc, [SectionEdit(section=2, pageStart=1)])
    body = doc.sections[1].footer
    body.is_linked_to_previous = False
    p = body.paragraphs[0]
    complex_field(p, [" PAGE "], "5")
    p.add_run(" 页 共 19 页")
    layout = describe_sections(doc)
    first = layout["sections"][0]["footer"]["default"]["paragraphs"]
    assert [p["fields"] for p in first if p["fields"]] == [["PAGE", "NUMPAGES"], ["PAGE", "NUMPAGES"], ["PAGE"]]
    assert layout["sections"][1]["footer"]["default"]["paragraphs"][0]["fields"] == ["PAGE"]


def three_sections():
    doc = Document()
    doc.core_properties.title = "旧项目报告"
    doc.add_paragraph("封面")
    doc.add_section()
    doc.add_paragraph("摘要")
    doc.add_section()
    doc.add_paragraph("正文")
    apply_section_edits(
        doc,
        [
            SectionEdit(section=1, differentFirstPage=True, evenAndOddHeaders=True),
            SectionEdit(
                section=2,
                pageFormat="upperRoman",
                pageStart=3,
                stories=[
                    {"kind": "header", "text": "题名：旧项目报告", "alignment": "left"},
                    {"kind": "header", "variant": "even", "text": "学校"},
                    {"kind": "footer", "text": "{PAGE}"},
                ],
            ),
            SectionEdit(section=3, pageStart=1, stories=[{"kind": "footer", "text": "{PAGE} / {SECTIONPAGES}"}]),
        ],
    )
    return doc


def test_archive_upgrades_legacy_snapshot_with_inherited_sections(tmp_path, monkeypatch):
    uid = archive(tmp_path, monkeypatch, three_sections())
    path = templates.get_template_original(uid).with_name("document.json")
    saved = json.loads(path.read_text())
    snapshot = saved.pop("sectionLayout")
    assert snapshot["evenAndOddHeaders"]
    assert snapshot["sections"][2]["header"]["default"]["definedIn"] == 2
    assert snapshot["sections"][2]["header"]["default"]["linkedToPrevious"]
    path.write_text(json.dumps(saved))
    assert templates.read_snapshot(uid)["sectionLayout"] == json.loads(path.read_text())["sectionLayout"] == snapshot


def test_live_export_applies_overrides_without_editing_previous_section(tmp_path, monkeypatch):
    doc = three_sections()
    uid = archive(tmp_path, monkeypatch, doc)
    edits = [
        SectionEdit(section=2, pageStart=1),
        SectionEdit(
            section=3,
            stories=[
                {"kind": "header", "text": "{TITLE}", "alignment": "right"},
                {"kind": "footer", "text": "第 {PAGE} 页 共 {NUMPAGES} 页"},
            ],
        ),
    ]
    original = templates.get_template_original(uid).read_bytes()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        url = "/templates/live/section-layout"
        files = {"original": ("file.docx", original)}
        assert client.post(url, files=files).json()["sections"][2]["header"]["default"]["linkedToPrevious"]
        response = client.post(
            url, files=files, data={"edit": json.dumps([e.model_dump(exclude_none=True) for e in edits])}
        )
        assert response.status_code == 200
        changed = describe_sections(Document(io.BytesIO(response.content)))
        assert changed["sections"][1]["pageStart"] == 1
        assert changed["sections"][1]["header"]["default"]["paragraphs"][0]["alignment"] == "left"
        assert changed["sections"][2]["header"]["default"]["paragraphs"] == [
            {"text": "旧项目报告", "fields": ["TITLE"], "alignment": "right"}
        ]
        assert changed["sections"][2]["footer"]["default"]["paragraphs"][0]["fields"] == ["PAGE", "NUMPAGES"]
        assert client.post(url, files=files, data={"edit": '[{"section":4}]'}).status_code == 400
        assert (
            client.post(
                url, files=files, data={"edit": '[{"section":1,"stories":[{"kind":"footer","linkedToPrevious":true}]}]'}
            ).status_code
            == 400
        )
        assert templates.get_template_original(uid).read_bytes() == original


def test_default_section_in_minimal_docx_and_first_section_explicit_start(tmp_path, monkeypatch):
    doc = Document()
    doc.add_paragraph("标题")
    body = doc.element.body
    body.remove(body.sectPr)
    uid = archive(tmp_path, monkeypatch, doc)
    result = templates.open_native_document(templates.get_template_original(uid))
    apply_section_edits(result, [SectionEdit(section=1, pageStart=1, stories=[{"kind": "footer", "text": "{PAGE}"}])])
    (section,) = describe_sections(result)["sections"]
    assert section["pageStart"] == 1
    assert section["footer"]["default"]["paragraphs"][0]["fields"] == ["PAGE"]
