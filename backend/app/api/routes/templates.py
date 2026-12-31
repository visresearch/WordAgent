"""Local template gallery endpoints."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, BeforeValidator, Field

from app.services.documents import templates

router = APIRouter(prefix="/templates")


def _normalize_newlines(value):
    # Browsers send multipart text with CRLF, including prompts written with LF.
    return value.replace("\r\n", "\n").replace("\r", "\n") if isinstance(value, str) else value


@router.get("")
def list_templates():
    return templates.list_templates()


@router.post("")
def save_template(
    template_id: Annotated[UUID, Form()],
    name: Annotated[str, Form(max_length=120)],
    instructions: Annotated[
        str, Form(max_length=templates.MAX_INSTRUCTIONS_LENGTH), BeforeValidator(_normalize_newlines)
    ],
    original: UploadFile = File(),
    document_json: UploadFile = File(),
    preview: UploadFile | None = File(None),
    original_format: Literal["binary"] = Form("binary"),
):
    try:
        source = original.file.read(templates.MAX_TEMPLATE_BYTES + 1)
        return templates.save_template(
            template_id,
            name,
            instructions,
            original.filename or "",
            source,
            document_json.file.read(templates.MAX_TEMPLATE_BYTES + 1),
            preview.file.read(templates.MAX_TEMPLATE_BYTES + 1) if preview else None,
        )
    except FileNotFoundError as exc:
        raise HTTPException(409, "Template archive is incomplete or has changed") from exc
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
    instructions: Annotated[
        str, Field(min_length=1, max_length=templates.MAX_INSTRUCTIONS_LENGTH), BeforeValidator(_normalize_newlines)
    ]
    previous: Annotated[
        str, Field(max_length=templates.MAX_INSTRUCTIONS_LENGTH + 1), BeforeValidator(_normalize_newlines)
    ]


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
    except ValueError as exc:
        raise HTTPException(422, "Invalid template snapshot") from exc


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
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc
