"""把本轮选区、附件和用户偏好组装成模型输入与记忆输入。"""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from langchain_core.messages import HumanMessage

from app.services import memory
from app.services.documents.context import build_document_name_by_id, format_document_range_line
from app.services.llm import client
from app.services.tools.file_tools import ocr_attachment_context

from .prompts import build_user_prompt


@dataclass(frozen=True)
class TurnInput:
    message: HumanMessage
    memory_user: str


async def _append_attachments(context_sections: list[str], attached_files: list[dict] | None) -> str:
    """向用户消息添加文件引用，返回图片使用说明。"""
    image_project_paths = []
    file_reference_parts = []
    for attachment in attached_files or []:
        file_id = attachment.get("file_id", "")
        filename = attachment.get("filename", "")
        project_path = attachment.get("project_path", f"uploads/{file_id}" if file_id else "")
        is_image = attachment.get("is_image", False)
        if is_image and project_path:
            image_project_paths.append(project_path)
        kind = " [image]" if is_image else ""
        file_reference_parts.append(f"- {filename}{kind} | project_path={project_path or '(unknown)'}")

    if file_reference_parts:
        context_sections.append(
            "[Attached Files]"
            "\nFiles are already uploaded under wence_data/project."
            "\nDo NOT assume file contents from metadata."
            "\nOnly project_path is shown; it is relative to that project root (e.g. uploads/...)."
            "\nCall `read_file` with exactly that project_path when file content is needed."
            "\nFor generate_document image runs, set url to the same project-relative path;"
            " the server resolves it to an absolute local path for the Word/WPS client."
            "\n" + "\n".join(file_reference_parts)
        )

    image_context = ""
    if image_project_paths:
        image_context = (
            "Images are local files referenced by project_path; image bytes are never embedded in model messages. "
            "Use the OCR text below when provided, or call `read_file(path)` when image content is needed."
        )
        ocr_context = await asyncio.to_thread(ocr_attachment_context, image_project_paths)
        if ocr_context:
            context_sections.append(ocr_context)
    return image_context


async def build_turn_input(
    message: str,
    *,
    mode: str,
    document_range: list[dict] | None,
    documents: list[dict],
    attached_files: list[dict] | None,
) -> TurnInput:
    """选区描述只拼接一次。记忆输入不含时间、用户偏好、旧记忆和附件说明。"""
    long_term = memory.build_long_term_memory_prompt() if memory.is_long_term_memory_enabled() else ""
    custom_prompt = client.get_custom_prompt()
    request_time = datetime.now().astimezone()
    sections = []
    memory_user = message
    if document_range:
        names = build_document_name_by_id(documents)
        ranges = "\n".join(f"  - {format_document_range_line(item, names)}" for item in document_range)
        selection = f"Please process based on the user-selected document content:\n{ranges}"
        memory_user += f"\n\n{selection}"
        if mode == "ask":
            selection = (
                f"User has selected the following document content:\n{ranges}"
                "\nPlease answer based on the above content."
            )
        sections.append(f"[Selected Document Ranges]\n{selection}")

    image_context = await _append_attachments(sections, attached_files)
    content = build_user_prompt(
        message,
        custom_prompt=custom_prompt,
        request_time=request_time,
        long_term_memory=long_term,
        context_sections=sections,
        image_context=image_context,
    )
    return TurnInput(message=HumanMessage(content=content, id=str(uuid4())), memory_user=memory_user)
