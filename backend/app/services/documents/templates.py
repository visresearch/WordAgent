"""Persist reusable document templates and create editable copies."""

import base64
import json
import re
import shutil
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from docx import Document
from lxml import etree
from lxml.etree import XMLSyntaxError

from app.core.config import get_wence_project_dir
from app.core.logging import get_logger
from app.services.documents.sections import describe_sections
from app.services.documents.view import pdf_preview

MAX_TEMPLATE_BYTES = 50 * 1024 * 1024
MAX_INSTRUCTIONS_LENGTH = 50_000
_SUPPORTED_SUFFIXES = {".doc", ".docx"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".emf", ".wmf"}
_FLAT_OPC = "http://schemas.microsoft.com/office/2006/xmlPackage"
_CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"


_prompt_lock = Lock()


class TemplateConflictError(ValueError):
    pass


def package_flat_opc(data: bytes) -> bytes:
    """Repackage Word's full-document Flat OPC export without rebuilding document content."""
    if not data or len(data) > MAX_TEMPLATE_BYTES:
        raise ValueError("Flat OPC export exceeds the file size limit")
    try:
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    except XMLSyntaxError as exc:
        raise ValueError("Invalid Flat OPC export") from exc
    if root.tag != f"{{{_FLAT_OPC}}}package" or root.getroottree().docinfo.doctype:
        raise ValueError("Invalid Flat OPC package")

    types = etree.Element(f"{{{_CONTENT_TYPES}}}Types", nsmap={None: _CONTENT_TYPES})
    parts = set()
    size = 0
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as document:
        for part in root:
            if part.tag != f"{{{_FLAT_OPC}}}part":
                continue
            name = part.get(f"{{{_FLAT_OPC}}}name", "")
            content_type = part.get(f"{{{_FLAT_OPC}}}contentType", "")
            segments = name[1:].split("/")
            if (
                not name.startswith("/")
                or any(segment in {"", ".", ".."} for segment in segments)
                or any(character in name for character in ("\\", "\x00", ":", "?", "#"))
                or name in parts
                or name == "/[Content_Types].xml"
                or not content_type
            ):
                raise ValueError("Invalid or duplicate Flat OPC package part")
            parts.add(name)
            xml = part.find(f"{{{_FLAT_OPC}}}xmlData")
            binary = part.find(f"{{{_FLAT_OPC}}}binaryData")
            if xml is not None and binary is None and len(xml) == 1:
                payload = etree.tostring(xml[0], encoding="UTF-8", xml_declaration=True)
            elif binary is not None and xml is None:
                try:
                    payload = base64.b64decode("".join((binary.text or "").split()), validate=True)
                except (ValueError, TypeError) as exc:
                    raise ValueError("Invalid binary Flat OPC package part") from exc
            else:
                raise ValueError("Invalid Flat OPC package part content")
            size += len(payload)
            if size > 4 * MAX_TEMPLATE_BYTES or len(payload) > MAX_TEMPLATE_BYTES:
                raise ValueError("Flat OPC export exceeds the unpacked size limit")
            document.writestr(name[1:], payload)
            etree.SubElement(types, f"{{{_CONTENT_TYPES}}}Override", PartName=name, ContentType=content_type)
        if not {"/_rels/.rels", "/word/document.xml"}.issubset(parts):
            raise ValueError("Flat OPC export does not contain a complete Word document")
        document.writestr("[Content_Types].xml", etree.tostring(types, encoding="UTF-8", xml_declaration=True))
    result = buffer.getvalue()
    if len(result) > MAX_TEMPLATE_BYTES:
        raise ValueError("DOCX export exceeds the file size limit")
    return result


def get_template_root() -> Path:
    root = get_wence_project_dir().resolve() / "template"
    root.mkdir(exist_ok=True)
    return root


def _get_folder(template_id: UUID) -> Path:
    folder = get_template_root() / str(template_id)
    if not folder.is_dir() or folder.is_symlink():
        raise FileNotFoundError("Template not found")
    return folder


def _get_file(folder: Path, name: str) -> Path:
    path = folder / name
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError("Template file not found")
    return path


def _read_metadata(folder: Path) -> dict:
    return json.loads(_get_file(folder, "metadata.json").read_text(encoding="utf-8"))


def list_templates() -> list[dict]:
    entries = []
    for folder in get_template_root().iterdir():
        try:
            template_id = UUID(folder.name)
            if str(template_id) == folder.name:
                entries.append(_read_metadata(_get_folder(template_id)))
        except (FileNotFoundError, ValueError):
            continue
    return sorted(entries, key=lambda entry: entry.get("createdAt", ""), reverse=True)


def get_template(template_id: UUID) -> dict:
    folder = _get_folder(template_id)
    instructions = _get_file(folder, "instructions.md").read_text(encoding="utf-8")
    return {**_read_metadata(folder), "instructions": instructions}


def update_instructions(template_id: UUID, instructions: str, previous: str) -> dict:
    if not instructions.strip() or len(instructions) > MAX_INSTRUCTIONS_LENGTH:
        raise ValueError("Markdown instructions must contain 1–50,000 characters")
    with _prompt_lock:
        path = _get_file(_get_folder(template_id), "instructions.md")
        if path.read_text(encoding="utf-8") != previous:
            raise TemplateConflictError("模板提示词已被修改，请重新打开模板后再保存。")
        with TemporaryDirectory(dir=path.parent) as stage:
            temporary = Path(stage) / "instructions.md"
            temporary.write_text(instructions, encoding="utf-8")
            temporary.replace(path)
        return get_template(template_id)


def open_native_document(source):
    try:
        with ZipFile(source) as package:
            if sum(member.file_size for member in package.infolist()) > 4 * MAX_TEMPLATE_BYTES:
                raise ValueError("Word document exceeds the unpacked size limit")
        document = Document(source)
        # A valid minimal DOCX may omit the trailing, default section properties.
        document.element.body.get_or_add_sectPr()
        return document
    except (BadZipFile, KeyError, XMLSyntaxError) as exc:
        raise ValueError("Invalid DOCX package") from exc


def read_snapshot(template_id: UUID) -> dict:
    path = _get_file(_get_folder(template_id), "document.json")
    snapshot = json.loads(path.read_bytes())
    if (snapshot.get("sectionLayout") or {}).get("version") != 1:
        source = get_template_original(template_id)
        if source.suffix == ".docx":
            snapshot["sectionLayout"] = describe_sections(open_native_document(source))
            # Upgrade the immutable legacy snapshot atomically; concurrent readers see a complete file.
            with TemporaryDirectory(dir=path.parent) as stage:
                prepared = Path(stage) / path.name
                prepared.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
                prepared.replace(path)
    return snapshot


def _extract_original_images(source: Path, folder: Path) -> None:
    """Keep the original embedded media, including header/footer and floating images."""
    with ZipFile(source) as package:
        total = 0
        for member in package.infolist():
            path = Path(member.filename)
            if path.parent.as_posix() != "word/media" or path.suffix.lower() not in _IMAGE_SUFFIXES:
                continue
            total += member.file_size
            if total > 4 * MAX_TEMPLATE_BYTES or member.file_size > MAX_TEMPLATE_BYTES:
                raise ValueError("Template media exceeds the unpacked size limit")
            if "\\" in path.name or (folder / path.name).exists():
                raise ValueError("Invalid or duplicate embedded image name")
            with package.open(member) as data, (folder / path.name).open("xb") as out:
                shutil.copyfileobj(data, out)


def prepare_template_archives() -> None:
    """Expose embedded media from older captures to the ordinary project file tools."""
    for folder in get_template_root().iterdir():
        if folder.is_symlink() or not folder.is_dir() or not (folder / "metadata.json").is_file():
            continue
        try:
            template_id = UUID(folder.name)
            source = get_template_original(template_id)
            assets = source.parent / "assets"
            originals = assets / "original"
            if source.suffix != ".docx" or assets.is_symlink() or originals.exists():
                continue
            assets.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=assets) as staging:
                prepared = Path(staging) / "original"
                prepared.mkdir()
                _extract_original_images(source, prepared)
                read_snapshot(template_id)
                prepared.rename(originals)
        except (KeyError, OSError, ValueError, BadZipFile) as exc:
            get_logger(__name__).warning("准备模板 %s 失败：%s", folder.name, exc)


def get_template_original(template_id: UUID) -> Path:
    folder = _get_folder(template_id)
    for suffix in (".docx", ".doc"):
        path = folder / f"original{suffix}"
        if path.is_file() and not path.is_symlink():
            return path
    raise FileNotFoundError("Template original not found")


def get_preview_page(template_id: UUID, page: int) -> bytes:
    return pdf_preview(_get_file(_get_folder(template_id), "preview.pdf"), page)


def get_template_cover(template_id: UUID) -> Path:
    folder = _get_folder(template_id)
    for suffix in (".png", ".jpg"):
        path = folder / f"cover{suffix}"
        if path.is_file() and not path.is_symlink():
            return path
    raise FileNotFoundError("Template cover not found")


def _extract_thumbnail(source: Path, folder: Path) -> bool:
    if source.suffix == ".doc":
        with source.open("rb") as stream:
            if stream.read(8) != bytes.fromhex("d0cf11e0a1b11ae1"):
                raise ValueError("The source is not a valid DOC file")
        return False
    try:
        with ZipFile(source) as package:
            entries = set(package.namelist())
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(entries):
                raise ValueError("The source is not a valid DOCX file")
            for name in ("docProps/thumbnail.png", "docProps/thumbnail.jpeg", "docProps/thumbnail.jpg"):
                if name not in entries or package.getinfo(name).file_size > 2 * 1024 * 1024:
                    continue
                preview = package.read(name)
                if preview.startswith(b"\x89PNG\r\n\x1a\n"):
                    (folder / "cover.png").write_bytes(preview)
                    return True
                if preview.startswith(b"\xff\xd8\xff"):
                    (folder / "cover.jpg").write_bytes(preview)
                    return True
    except BadZipFile as exc:
        raise ValueError("The source is not a valid DOCX file") from exc
    return False


def _cover_lines(document: dict) -> list[dict]:
    paragraphs = document["paragraphs"]
    styles = document.get("styles", {})
    first_page = next(
        (
            block["pageStart"]
            for block in paragraphs
            if isinstance(block, dict) and isinstance(block.get("pageStart"), int) and block["pageStart"] > 0
        ),
        None,
    )
    lines = []
    for block in paragraphs:
        if not isinstance(block, dict):
            continue
        page = block.get("pageStart")
        if first_page is not None and isinstance(page, int) and page > first_page:
            break
        runs = block.get("runs")
        if not isinstance(runs, list):
            continue
        text = "".join(
            str(run.get("text") or "").replace("\r", " ").replace("\n", " ") for run in runs if isinstance(run, dict)
        ).strip()
        if not text:
            continue
        paragraph_style = styles.get(str(block.get("pStyle")), [])
        style_name = str(paragraph_style[7]) if isinstance(paragraph_style, list) and len(paragraph_style) > 7 else ""
        lines.append(
            {
                "text": text[:120],
                "heading": not lines or bool(re.search(r"title|heading|标题|题目", style_name, re.I)),
                "centered": isinstance(paragraph_style, list)
                and bool(paragraph_style)
                and paragraph_style[0] in (1, "center"),
            }
        )
        if len(lines) >= 8:
            break
    return lines


def _archive_images(document: dict, folder: Path, destination: Path) -> None:
    """Keep converter-exported images alongside the JSON across cache cleanup."""
    project = get_wence_project_dir().resolve()
    cache_dirs = {project / "temp", project / "uploads"}
    archived: dict[Path | str, str] = {}
    image_types = {"jpeg": ".jpg", "svg+xml": ".svg", "tiff": ".tif"}
    assets = folder / "assets"

    def archive_data(url: str) -> str:
        if url in archived:
            return archived[url]
        header, separator, payload = url.partition(",")
        media = re.fullmatch(r"data:image/([a-z0-9.+-]+);base64", header, re.I)
        if not media or not separator:
            raise ValueError("Invalid embedded template image")
        subtype = media[1].lower()
        suffix = image_types.get(subtype, "." + subtype)
        if suffix not in _IMAGE_SUFFIXES:
            raise ValueError("Unsupported embedded template image")
        name = f"{len(archived) + 1}{suffix}"
        (assets / name).write_bytes(base64.b64decode(payload, validate=True))
        archived[url] = (destination / "assets" / name).relative_to(project).as_posix()
        return archived[url]

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key == "url" and isinstance(item, str) and item.lower().startswith("data:image/"):
                    value[key] = archive_data(item)
                elif (
                    key == "url"
                    and isinstance(item, str)
                    and not item.startswith(("data:", "http:", "https:", "file:"))
                ):
                    source = (project / item).resolve()
                    if source.parent in cache_dirs and source.suffix.lower() in _IMAGE_SUFFIXES and source.is_file():
                        if source not in archived:
                            name = f"{len(archived) + 1}{source.suffix.lower()}"
                            shutil.copyfile(source, assets / name)
                            archived[source] = (destination / "assets" / name).relative_to(project).as_posix()
                        value[key] = archived[source]
                else:
                    visit(item)

    visit(document)


def save_template(
    template_id: UUID,
    name: str,
    instructions: str,
    original_name: str,
    original: bytes,
    raw_json: bytes,
    preview: bytes | None = None,
) -> dict:
    name = name.strip()
    if not name or len(name) > 120 or not instructions.strip() or len(instructions) > MAX_INSTRUCTIONS_LENGTH:
        raise ValueError("A template requires a name and Markdown instructions")
    original_name = re.split(r"[/\\]", original_name)[-1]
    suffix = Path(original_name).suffix.lower()
    if suffix not in _SUPPORTED_SUFFIXES:
        raise ValueError("Only DOC and DOCX templates are supported")
    if not original or not raw_json or max(len(original), len(raw_json)) > MAX_TEMPLATE_BYTES:
        raise ValueError("Each template file must contain between 1 byte and 50 MB")
    document = json.loads(raw_json)
    if not isinstance(document, dict) or not isinstance(document.get("paragraphs"), list):
        raise ValueError("A full DocxJSON document is required")
    if not isinstance(document.get("styles", {}), dict) or document.get("_lightweight"):
        raise ValueError("A full DocxJSON document is required")

    root = get_template_root()
    destination = root / str(template_id)
    if destination.exists():
        return _read_metadata(_get_folder(template_id))

    # Publish the complete folder together so file tools and the gallery see the same archive.
    with TemporaryDirectory(prefix=".archiving-", dir=root) as temporary:
        folder = Path(temporary) / "template"
        folder.mkdir()
        source = folder / f"original{suffix}"
        source.write_bytes(original)
        has_thumbnail = _extract_thumbnail(source, folder)
        assets = folder / "assets"
        assets.mkdir()
        if suffix == ".docx":
            originals = assets / "original"
            originals.mkdir()
            _extract_original_images(source, originals)
            document["sectionLayout"] = describe_sections(open_native_document(source))
        _archive_images(document, folder, destination)
        preview_pages = 0
        if preview:
            if len(preview) > MAX_TEMPLATE_BYTES:
                raise ValueError("Template preview exceeds 50 MB")
            pdf = folder / "preview.pdf"
            pdf.write_bytes(preview)
            preview_pages = pdf_preview(pdf)
        metadata = {
            "previewPages": preview_pages,
            "id": str(template_id),
            "name": name,
            "originalName": original_name,
            "format": suffix[1:],
            "createdAt": datetime.now(UTC).isoformat(),
            "hasThumbnail": has_thumbnail,
            "coverLines": _cover_lines(document),
        }
        (folder / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        (folder / "document.json").write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        (folder / "instructions.md").write_text(
            instructions if instructions.endswith("\n") else instructions + "\n", encoding="utf-8"
        )
        try:
            folder.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            return _read_metadata(_get_folder(template_id))
    return metadata


def create_template_copy(template_id: UUID) -> Path:
    original = get_template_original(template_id)
    metadata = _read_metadata(original.parent)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", metadata["name"]).strip(" .")[:75] or "Template"
    folder = get_wence_project_dir() / "documents" / uuid4().hex
    folder.mkdir(parents=True)
    copy = folder / f"{name}{original.suffix}"
    try:
        shutil.copyfile(original, copy)
    except OSError:
        shutil.rmtree(folder)
        raise
    return copy.resolve()
