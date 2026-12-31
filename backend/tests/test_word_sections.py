"""Section content comes from an editor snapshot, never from the archived original."""

import json
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.routes.templates import router
from app.services.documents import templates
from app.services.documents.sections import SectionEdit


@pytest.mark.parametrize("suffix,original", [("docx", b"PK\x03\x04opaque"), ("doc", bytes.fromhex("d0cf11e0a1b11ae1"))])
def test_section_layout_uses_only_the_editor_snapshot(tmp_path, monkeypatch, suffix, original):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    uid = uuid4()
    footer = {"default": {"paragraphs": [{"text": "第 3 页", "fields": ["PAGE"]}], "linkedToPrevious": None}}
    layout = {"version": 1, "evenAndOddHeaders": True, "sections": [{"section": 1, "footer": footer}]}
    snapshot = {"paragraphs": [], "sectionLayout": layout}
    templates.save_template(uid, "报告", "示例", f"模板.{suffix}", original, json.dumps(snapshot).encode())
    source = templates.get_template_original(uid)
    assert source.read_bytes() == original
    source.unlink()
    assert templates.read_snapshot(uid) == snapshot


def test_legacy_snapshot_is_not_patched_from_the_word_file(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "get_wence_project_dir", lambda: tmp_path)
    uid = uuid4()
    templates.save_template(uid, "旧模板", "说明", "模板.docx", b"PK\x03\x04opaque", b'{"paragraphs":[]}')
    snapshot = templates.get_template_original(uid).with_name("document.json")
    before = snapshot.read_bytes()
    assert templates.read_snapshot(uid) == {"paragraphs": []}
    assert snapshot.read_bytes() == before


def test_server_does_not_accept_word_files_for_section_processing():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        for edit in (None, '[{"section":1,"pageStart":3}]'):
            response = client.post(
                "/templates/live/section-layout",
                files={"original": ("report.docx", b"PK")},
                data={"edit": edit} if edit else {},
            )
            assert response.status_code in (404, 405)


def test_editor_commands_still_validate_numbering_and_story_linkage():
    assert SectionEdit(section=2, pageStart=1).pageStart == 1
    with pytest.raises(ValidationError):
        SectionEdit(section=2, pageStart=-1)
    with pytest.raises(ValidationError):
        SectionEdit(section=2, stories=[{"kind": "footer", "linkedToPrevious": True, "text": "第 {PAGE} 页"}])
