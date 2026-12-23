"""Local template gallery endpoints."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.services.documents import templates

router = APIRouter(prefix="/templates")


@router.get("")
def list_templates():
    return templates.list_templates()


@router.post("")
def save_template(
    template_id: UUID = Form(),
    name: str = Form(max_length=120),
    instructions: str = Form(max_length=templates.MAX_INSTRUCTIONS_LENGTH),
    original: UploadFile = File(),
    document_json: UploadFile = File(),
    preview: UploadFile | None = File(None),
    original_format: Literal["binary", "flat-opc"] = Form("binary"),
):
    try:
        source = original.file.read(templates.MAX_TEMPLATE_BYTES + 1)
        if original_format == "flat-opc":
            source = templates.package_flat_opc(source)
        return templates.save_template(
            template_id,
            name,
            instructions,
            original.filename or "",
            source,
            document_json.file.read(templates.MAX_TEMPLATE_BYTES + 1),
            preview.file.read(templates.MAX_TEMPLATE_BYTES + 1) if preview else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{template_id}")
def get_template(template_id: UUID):
    try:
        return templates.get_template(template_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{template_id}/cover")
def get_cover(template_id: UUID):
    try:
        return FileResponse(templates.get_template_cover(template_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{template_id}/file")
def download_original(template_id: UUID):
    try:
        original = templates.get_template_original(template_id)
        return FileResponse(original, filename=templates.get_template(template_id)["originalName"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{template_id}/copy")
def create_copy(template_id: UUID):
    try:
        return {"path": str(templates.create_template_copy(template_id))}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class InstructionsUpdate(BaseModel):
    instructions: str = Field(min_length=1, max_length=templates.MAX_INSTRUCTIONS_LENGTH)
    previous: str = Field(max_length=templates.MAX_INSTRUCTIONS_LENGTH + 1)


@router.put("/{template_id}/instructions")
def update_instructions(template_id: UUID, update: InstructionsUpdate):
    try:
        return templates.update_instructions(template_id, update.instructions, update.previous)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except templates.TemplateConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/{template_id}/snapshot")
def snapshot(template_id: UUID):
    try:
        return templates.read_snapshot(template_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/output/{output_id}/file", include_in_schema=False)
def download_previous_draft(output_id: UUID):
    """Resolve download links already present in chat history."""
    folder = templates.get_wence_project_dir().resolve() / "documents" / output_id.hex
    documents = [path for path in folder.glob("*.docx") if not path.name.startswith((".~", "~$"))]
    if len(documents) != 1 or documents[0].resolve() != documents[0] or not documents[0].is_file():
        raise HTTPException(404, "Document not found")
    return FileResponse(documents[0], filename=documents[0].name)


@router.get("/{template_id}/pages/{page}")
def preview_page(template_id: UUID, page: int):
    try:
        return Response(
            templates.get_preview_page(template_id, page),
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=86400"},
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/live/section-layout")
def live_section_layout(original: UploadFile = File(), edit: str | None = Form(None)):
    """Inspect the Word host's in-memory DOCX export or return a separately patched copy."""
    from io import BytesIO

    from pydantic import TypeAdapter

    from app.services.documents.sections import SectionEdit, apply_section_edits, describe_sections, drop_unused_stories

    data = original.file.read(templates.MAX_TEMPLATE_BYTES + 1)
    try:
        if not data or len(data) > templates.MAX_TEMPLATE_BYTES:
            raise ValueError("Word export exceeds the file size limit")
        document = templates.open_native_document(BytesIO(data))
        if edit is None:
            return describe_sections(document)
        apply_section_edits(
            document, TypeAdapter(list[SectionEdit]).validate_json(edit), document.core_properties.title
        )
        drop_unused_stories(document)
        result = BytesIO()
        document.save(result)
        return Response(
            result.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
