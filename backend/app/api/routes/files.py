"""
文件上传路由

提供附件上传、查询、清理接口。
上传的文件保存在 wence_data/project/uploads/ 目录下，以 UUID 命名防止冲突。
"""

import asyncio
import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.config import get_upload_dir, get_wence_project_dir
from app.services.documents.image_storage import MAX_IMAGE_BYTES, save_image_bytes
from app.services.documents.templates import is_template_image_path
from app.services.documents.view import MAX_PDF_BYTES, ViewMode, render_document_view

router = APIRouter()

# 上传目录
UPLOAD_DIR = get_upload_dir()

# 同一附件在上传和历史消息预览时使用相同的 MIME 类型。
IMAGE_CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

ALLOWED_EXTENSIONS = {
    *IMAGE_CONTENT_TYPES,
    ".pdf",
    ".docx",
    ".txt",
    ".md",
    ".csv",
    ".yml",
    ".yaml",
    ".ymal",  # 兼容历史/误写扩展名
}

# 单文件最大 50MB
MAX_FILE_SIZE = 50 * 1024 * 1024

# ============== 响应模型 ==============


class UploadedFileInfo(BaseModel):
    """单个上传文件的信息"""

    file_id: str
    filename: str
    size: int
    content_type: str
    is_image: bool
    project_path: str
    absolute_path: str


class UploadResponse(BaseModel):
    """上传响应"""

    success: bool
    files: list[UploadedFileInfo] = []
    error: str | None = None


# ============== 工具函数 ==============


def _is_allowed_extension(filename: str) -> bool:
    """检查文件扩展名是否在允许列表中"""
    suffix = Path(filename).suffix.lower()
    return suffix in ALLOWED_EXTENSIONS


def _get_content_type(filename: str) -> str:
    """获取文件 MIME 类型"""
    image_type = IMAGE_CONTENT_TYPES.get(Path(filename).suffix.lower())
    if image_type:
        return image_type
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


def get_file_path(file_id: str) -> Path | None:
    """根据 file_id 获取文件路径（安全校验）"""
    # file_id 格式: uuid_originalname
    file_path = UPLOAD_DIR / file_id
    if file_path.exists() and file_path.is_file() and file_path.resolve().parent == UPLOAD_DIR.resolve():
        return file_path
    return None


def get_file_project_path(file_id: str) -> str | None:
    """根据 file_id 获取 project 根目录下的相对路径（如 uploads/xxx）。"""
    file_path = get_file_path(file_id)
    if not file_path:
        return None
    project_root = get_wence_project_dir().resolve()
    try:
        return file_path.resolve().relative_to(project_root).as_posix()
    except Exception:
        return None


# ============== 路由 ==============


@router.post("/image")
async def save_document_image(file: UploadFile = File(...)):
    """Office.js transfers image bytes here; only the saved path enters document JSON."""
    content = await file.read(MAX_IMAGE_BYTES + 1)
    try:
        path = await asyncio.to_thread(save_image_bytes, content, file.content_type or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"url": str(path), "project_path": f"temp/{path.name}", "saved": True}


@router.post("/document-view/{request_id}")
async def save_document_view(
    request_id: uuid.UUID,
    page_start: int = Query(ge=1),
    page_end: int = Query(ge=1),
    mode: ViewMode = Query(),
    file: UploadFile = File(),
):
    """Rasterize the editor's PDF snapshot. Only the generated PNGs are retained."""
    pdf = await file.read(MAX_PDF_BYTES + 1)
    try:
        await asyncio.to_thread(render_document_view, pdf, request_id, page_start, page_end, mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"success": True}


@router.post("/upload", response_model=UploadResponse)
async def upload_files(files: list[UploadFile] = File(...)):
    """
    上传一个或多个文件

    支持格式: png, jpg, jpeg, gif, webp, bmp, pdf, docx, txt, md, csv, yml, yaml, ymal
    单文件最大 50MB
    返回每个文件在 project 下的路径，供 agent 后续通过 read_file 工具读取
    """
    results: list[UploadedFileInfo] = []

    for upload_file in files:
        filename = upload_file.filename or "unknown"

        # 校验扩展名
        if not _is_allowed_extension(filename):
            continue

        # 读取文件内容
        content = await upload_file.read()

        # 校验大小
        if len(content) > MAX_FILE_SIZE:
            continue

        # 生成唯一文件名
        file_id = f"{uuid.uuid4().hex}_{filename}"
        save_path = UPLOAD_DIR / file_id
        save_path.write_bytes(content)

        content_type = _get_content_type(filename)
        is_image = content_type in IMAGE_CONTENT_TYPES.values()
        project_path = get_file_project_path(file_id) or f"uploads/{file_id}"

        results.append(
            UploadedFileInfo(
                file_id=file_id,
                filename=filename,
                size=len(content),
                content_type=content_type,
                is_image=is_image,
                project_path=project_path,
                absolute_path=str(save_path.resolve()),
            )
        )

    return UploadResponse(success=True, files=results)


@router.delete("/upload/{file_id}")
async def delete_uploaded_file(file_id: str):
    """删除已上传的文件"""
    file_path = get_file_path(file_id)
    if file_path:
        file_path.unlink(missing_ok=True)
        return {"success": True}
    return {"success": False, "error": "文件不存在"}


@router.get("/file")
async def get_uploaded_file(path: str = Query(..., description="Project-relative file path, e.g. uploads/xxx.png")):
    """读取 project 下的文件（用于 Office 插件拉取图片）。"""
    raw = path.strip().replace("\\", "/").lstrip("/")
    if not raw:
        raise HTTPException(status_code=400, detail="path 不能为空")

    relative = Path(raw)
    if ".." in relative.parts or ":" in raw or "\x00" in raw:
        raise HTTPException(status_code=403, detail="非法路径")
    # 模板只公开归档图片，不开放整个模板目录。
    template_image = is_template_image_path(relative)
    if not template_image and not raw.startswith(("uploads/", "temp/")):
        raise HTTPException(status_code=403, detail="不允许访问该路径")

    target = get_wence_project_dir().resolve() / relative
    if target.resolve() != target:
        raise HTTPException(status_code=403, detail="非法路径")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")

    headers = {"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"} if template_image else None
    return FileResponse(path=target, media_type=_get_content_type(target.name), headers=headers)
