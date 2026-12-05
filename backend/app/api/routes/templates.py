"""Local template gallery endpoints."""

from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.services import templates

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
):
    try:
        return templates.save_template(
            template_id, name, instructions, original.filename or "",
            original.file.read(templates.MAX_TEMPLATE_BYTES + 1),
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


class WritingRequest(BaseModel):
    brief: str = Field(min_length=1, max_length=50_000)


@router.post("/{template_id}/write")
async def write(template_id: UUID, request: WritingRequest):
    from app.services.template_agent import write_article
    try:
        return await write_article(template_id, request.brief)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, "模板写作失败，请检查模型连接或重试。") from exc


@router.get("/output/{output_id}/file")
def download_output(output_id: UUID):
    from app.services.template_writer import generated_file
    try:
        path = generated_file(output_id)
        return FileResponse(path, filename=path.name)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/{template_id}/pages/{page}")
def preview_page(template_id: UUID, page: int):
    try:
        return Response(templates.get_preview_page(template_id, page), media_type="image/png",
                        headers={"Cache-Control": "private, max-age=86400"})
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/output/{output_id}/open")
def open_output(output_id: UUID):
    from app.services.template_writer import generated_file
    try:
        return {"path": str(generated_file(output_id))}
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/live/section-layout")
def live_section_layout(original: UploadFile = File(), edit: str | None = Form(None)):
    """Inspect the Word host's in-memory DOCX export or return a separately patched copy."""
    from io import BytesIO
    from pydantic import TypeAdapter
    from app.services.word_sections import SectionEdit, apply_section_edits, describe_sections, drop_unused_stories
    data = original.file.read(templates.MAX_TEMPLATE_BYTES + 1)
    try:
        if not data or len(data) > templates.MAX_TEMPLATE_BYTES:
            raise ValueError("Word export exceeds the file size limit")
        document = templates.open_native_document(BytesIO(data))
        if edit is None:
            return describe_sections(document)
        apply_section_edits(document, TypeAdapter(list[SectionEdit]).validate_json(edit), document.core_properties.title)
        drop_unused_stories(document)
        result = BytesIO()
        document.save(result)
        return Response(result.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
