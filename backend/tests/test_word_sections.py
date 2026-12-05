import io
import json
from uuid import uuid4

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.templates import router
from app.services import templates
from app.services.template_writer import TemplateBlock, compose_document
from app.services.word_sections import SectionEdit, apply_section_edits, describe_sections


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


def test_protects_complex_and_simple_results_repairs_only_literal_totals(tmp_path, monkeypatch):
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
    uid = archive(tmp_path, monkeypatch, doc)
    out = compose_document(uid, "成稿", [TemplateBlock(source=0, through=2)])
    result = Document(tmp_path / out["path"])
    first = result.sections[0].footer._element
    assert len(first.xpath(".//w:fldSimple")) == 2
    assert [t.text for t in first.xpath(".//w:t") if t.text == "22"] == ["22", "22"]
    assert len(first.xpath(".//w:fldSimple/w:r/w:t[.='22']")) == 1
    assert [f.get(qn("w:instr")).strip() for f in first.xpath(".//w:fldSimple")] == ["NUMPAGES"] * 2
    assert result.sections[1].footer._element.xpath(".//w:fldSimple")[0].get(qn("w:instr")).strip() == "SECTIONPAGES"


def three_sections():
    doc = Document()
    doc.core_properties.title = "旧项目报告"
    doc.add_paragraph("封面")
    doc.add_section()
    doc.add_paragraph("摘要")
    doc.add_section()
    doc.add_paragraph("正文")
    apply_section_edits(doc, [
        SectionEdit(section=1, differentFirstPage=True, evenAndOddHeaders=True),
        SectionEdit(section=2, pageFormat="upperRoman", pageStart=3, stories=[
            {"kind": "header", "text": "题名：旧项目报告", "alignment": "left"},
            {"kind": "header", "variant": "even", "text": "学校"},
            {"kind": "footer", "text": "{PAGE}"}]),
        SectionEdit(section=3, pageStart=1, stories=[{"kind": "footer", "text": "{PAGE} / {SECTIONPAGES}"}]),
    ])
    return doc


@pytest.mark.parametrize(("selection", "owners"), [([4], [3]), ([4, 0, 2, 4], [3, 1, 2, 3]), ([0, 4], [1, 3])])
def test_reordered_sections_inherit_from_correct_source_and_archive_upgrades(tmp_path, monkeypatch, selection, owners):
    uid = archive(tmp_path, monkeypatch, three_sections())
    path = templates.get_template_original(uid).with_name("document.json")
    saved = json.loads(path.read_text())
    snapshot = saved.pop("sectionLayout")
    assert snapshot["evenAndOddHeaders"]
    assert snapshot["sections"][2]["header"]["default"]["definedIn"] == 2
    assert snapshot["sections"][2]["header"]["default"]["linkedToPrevious"]
    path.write_text(json.dumps(saved))
    assert templates.read_snapshot(uid)["sectionLayout"] == json.loads(path.read_text())["sectionLayout"] == snapshot
    out = compose_document(uid, "新报告", [TemplateBlock(source=i) for i in selection])
    assert out["sourceSections"] == owners
    result = Document(tmp_path / out["path"])
    for i, owner in enumerate(owners):
        section = describe_sections(result)["sections"][i]
        original = snapshot["sections"][owner - 1]
        assert (section["pageFormat"], section["pageStart"]) == (original["pageFormat"], original["pageStart"])
        names = [p["text"] for p in section["header"]["default"]["paragraphs"]]
        assert ("题名：新报告" in names) == (owner > 1)
        assert section["differentFirstPage"] == (owner == 1)
        assert any("学校" == p["text"] for p in section["header"]["even"]["paragraphs"]) == (owner > 1)
        assert section["footer"]["default"]["paragraphs"] == original["footer"]["default"]["paragraphs"] or owner == 1


def test_live_export_and_template_apply_same_overrides_without_editing_previous_section(tmp_path, monkeypatch):
    doc = three_sections()
    uid = archive(tmp_path, monkeypatch, doc)
    edits = [SectionEdit(section=2, pageStart=1),
             SectionEdit(section=3, stories=[{"kind": "header", "text": "{TITLE}", "alignment": "right"},
                                             {"kind": "footer", "text": "第 {PAGE} 页 共 {NUMPAGES} 页"}])]
    out = compose_document(uid, "新题名", [TemplateBlock(source=0, through=4)], edits)
    layout = describe_sections(Document(tmp_path / out["path"]))
    assert layout["sections"][1]["pageStart"] == 1
    assert layout["sections"][1]["header"]["default"]["paragraphs"][0]["alignment"] == "left"
    assert layout["sections"][2]["header"]["default"]["paragraphs"] == [
        {"text": "新题名", "fields": ["TITLE"], "alignment": "right"}]
    original = templates.get_template_original(uid).read_bytes()
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        url = "/templates/live/section-layout"
        files = {"original": ("file.docx", original)}
        assert client.post(url, files=files).json()["sections"][2]["header"]["default"]["linkedToPrevious"]
        response = client.post(url, files=files, data={"edit": json.dumps([e.model_dump(exclude_none=True) for e in edits])})
        assert response.status_code == 200
        changed = describe_sections(Document(io.BytesIO(response.content)))
        assert changed["sections"][2]["footer"] == layout["sections"][2]["footer"]
        assert client.post(url, files=files, data={"edit": '[{"section":4}]'}).status_code == 400
        assert client.post(url, files=files, data={"edit": '[{"section":1,"stories":[{"kind":"footer","linkedToPrevious":true}]}]'}).status_code == 400
        assert templates.get_template_original(uid).read_bytes() == original

def test_default_section_in_minimal_docx_and_first_section_explicit_start(tmp_path, monkeypatch):
    doc = Document()
    doc.add_paragraph("标题")
    body = doc.element.body
    body.remove(body.sectPr)
    uid = archive(tmp_path, monkeypatch, doc)
    new = compose_document(uid, "新标题", [TemplateBlock(source=0)],
                           [SectionEdit(section=1, stories=[{"kind": "footer", "text": "{PAGE}"}])])
    assert len(Document(tmp_path / new["path"]).sections) == 1

    doc = Document()
    doc.add_paragraph("正文")
    apply_section_edits(doc, [SectionEdit(section=1, pageStart=1)])
    p = doc.sections[0].footer.paragraphs[0]
    complex_field(p, [" PAGE "], "1")
    p.add_run(" 页 共 6 页")
    doc.add_section()
    doc.add_paragraph("附录")
    uid = archive(tmp_path, monkeypatch, doc)
    out = compose_document(uid, "报告", [TemplateBlock(source=0, through=2)])
    result = Document(tmp_path / out["path"])
    assert result.sections[0].footer._element.xpath(".//w:fldSimple")[0].get(qn("w:instr")).strip() == "NUMPAGES"
