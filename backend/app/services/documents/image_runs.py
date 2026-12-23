"""解析生成文档中的图片引用，按原图比例补全尺寸。"""

import base64
import importlib
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen

from app.core.config import get_temp_dir, get_wence_project_dir
from app.core.logging import get_logger

logger = get_logger(__name__)


def _download_remote_image(url: str) -> str | None:
    """Download remote image URL to local wence_data/project/temp and return local path."""
    try:
        parsed = urlparse(url)
        ext = Path(parsed.path).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}:
            ext = ".png"

        temp_dir = get_temp_dir()
        filename = f"image_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{ext}"
        file_path = temp_dir / filename

        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=20) as resp:
            file_path.write_bytes(resp.read())
        return str(file_path)
    except Exception as e:
        logger.error(f"[generate_document] ⚠️ 下载图片失败: {e}")
        return None


def _save_data_image(data_url: str) -> str | None:
    """Decode data:image URL to local file path."""
    try:
        match = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", data_url, flags=re.DOTALL)
        if not match:
            return None

        ext_map = {
            "jpeg": ".jpg",
            "jpg": ".jpg",
            "png": ".png",
            "gif": ".gif",
            "svg+xml": ".svg",
            "webp": ".webp",
            "bmp": ".bmp",
        }
        ext = ext_map.get(match.group(1).lower(), ".png")

        temp_dir = get_temp_dir()
        filename = f"image_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{ext}"
        file_path = temp_dir / filename

        raw = base64.b64decode(match.group(2), validate=False)
        file_path.write_bytes(raw)
        return str(file_path)
    except Exception as e:
        logger.error(f"[generate_document] ⚠️ 保存 base64 图片失败: {e}")
        return None


def _resolve_local_image_path(path_or_url: str) -> str | None:
    """Resolve local image path from raw path / file:// URL / project-relative path."""
    raw = str(path_or_url or "").strip()
    if not raw:
        return None

    try:
        candidate_str = raw
        if raw.lower().startswith("file://"):
            parsed = urlparse(raw)
            decoded_path = unquote(parsed.path or "")
            if parsed.netloc:
                # UNC path, e.g. file://server/share/a.png
                decoded_path = f"//{parsed.netloc}{decoded_path}"
            # Windows drive path in file URL can become /C:/...
            if re.match(r"^/[a-zA-Z]:/", decoded_path):
                decoded_path = decoded_path[1:]
            candidate_str = decoded_path or ""

        if not candidate_str:
            return None

        candidate = Path(candidate_str).expanduser()
        if not candidate.is_absolute():
            candidate = get_wence_project_dir() / candidate
        candidate = candidate.resolve(strict=False)
        if candidate.exists() and candidate.is_file():
            return str(candidate)
    except Exception:
        return None

    return None


def _to_positive_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
        if number > 0:
            return number
    except Exception:
        pass
    return None


def _read_image_size(path: str) -> tuple[float, float] | None:
    """Read image intrinsic width/height by Pillow when available."""
    try:
        pil_image_module = importlib.import_module("PIL.Image")
        open_image = getattr(pil_image_module, "open", None)
        if open_image is None:
            return None
        with open_image(path) as image:
            width, height = image.size
            if width > 0 and height > 0:
                return float(width), float(height)
    except Exception:
        return None
    return None


def ensure_image_payload_shape(doc_dict: dict) -> None:
    """Normalize image runs to a single `url` field and resolve local paths when possible."""
    paragraphs = doc_dict.get("paragraphs")
    if not isinstance(paragraphs, list):
        return

    for para in paragraphs:
        if not isinstance(para, dict):
            continue
        runs = para.get("runs")
        if not isinstance(runs, list):
            continue

        for run in runs:
            if not isinstance(run, dict):
                continue
            if run.get("text") is not None or run.get("formula") is not None:
                continue

            # 这里是图片 run（无 text 字段）
            run.setdefault("type", "inline")
            raw_url = str(run.get("url") or "").strip()

            normalized_url = raw_url
            if raw_url.startswith("data:image/"):
                local_path = _save_data_image(raw_url)
                if local_path:
                    normalized_url = local_path
            elif raw_url.startswith("http://") or raw_url.startswith("https://"):
                local_path = _download_remote_image(raw_url)
                if local_path:
                    normalized_url = local_path
            elif raw_url:
                local_path = _resolve_local_image_path(raw_url)
                if local_path:
                    normalized_url = local_path

            if normalized_url:
                run["url"] = normalized_url
            else:
                run.pop("url", None)

            if run.get("url") and _resolve_local_image_path(str(run.get("url") or "")) is None:
                logger.error(f"[generate_document] ⚠️ 图片未获取到本地路径，可能插入失败: url={run.get('url')}")

            # 若宽高缺失，则按原图尺寸/比例补齐，避免拉伸变形
            width_value = _to_positive_float(run.get("width"))
            height_value = _to_positive_float(run.get("height"))
            has_width = width_value is not None
            has_height = height_value is not None
            if has_width and has_height:
                continue
            local_image_path = _resolve_local_image_path(str(run.get("url") or ""))
            if not local_image_path:
                continue
            image_size = _read_image_size(local_image_path)
            if not image_size:
                continue
            native_width, native_height = image_size
            if native_width <= 0 or native_height <= 0:
                continue

            # 两边都缺失：使用图片原始尺寸
            if not has_width and not has_height:
                run["width"] = native_width
                run["height"] = native_height
                continue

            # 仅缺一边：按原图比例推导另一边，避免破坏长宽比
            if has_width and not has_height and width_value is not None:
                run["height"] = width_value * native_height / native_width
                continue
            if has_height and not has_width and height_value is not None:
                run["width"] = height_value * native_width / native_height
